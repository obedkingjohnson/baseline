import { apiFetch, apiFetchAll } from '@/utils/api'
import { useState, useEffect, useCallback, useMemo } from 'react'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  RefreshCw, ChevronDown, ChevronRight, Loader2, X,
} from 'lucide-react'
import {
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  LineChart, Line, ReferenceLine, Legend,
} from 'recharts'
import ContentCard from '@/components/ContentCard'
import DataTable from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import StatusBadge from '@/components/StatusBadge'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import { AIX_HEALTH_CATEGORIES, normalizeCategoryKey } from '@/config/healthCatalog'
import { displayedHealthScore, estateHealth, healthGradeFrom, HEALTH_GRADE_LABEL, worstScoreByDay } from '@/utils/healthSeverity'
import { Button } from '@/components/ui/button'
import { ButtonGroup } from '@/components/ui/button-group'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'


const GRADE_TINT: Record<string, string> = {
  Critical: '#F3E4E1',
  Moderate: '#F4EBD7',
  Low: '#E4EAF1',
  Pass: '#E3F0E6',
}

const SERIES_INK = ['#A35D58', '#A6854A', '#4E8A66']

function formatTrendDay(value: string): string {
  const date = new Date(`${value}T00:00:00Z`)
  if (Number.isNaN(date.getTime())) return value
  return `${date.getUTCDate()} ${date.toLocaleString('en-GB', { month: 'short', timeZone: 'UTC' })}`
}

function weeklyTicks(dates: string[]): string[] {
  if (!dates.length) return []
  const picked: string[] = []
  for (let index = 0; index < dates.length; index += 7) picked.push(dates[index])
  const last = dates[dates.length - 1]
  if (picked[picked.length - 1] !== last) {
    const gap = dates.length - 1 - dates.indexOf(picked[picked.length - 1])
    if (gap < 4) picked[picked.length - 1] = last
    else picked.push(last)
  }
  return picked
}

const cardVariants = {
  hidden: { y: 4 },
  visible: {
    y: 0,
    transition: { duration: 0.15, ease: [0.4, 0, 0.2, 1] as [number, number, number, number] },
  },
}

function timeAgo(dateStr: string): string {
  const now = new Date()
  const then = new Date(dateStr)
  const diffSec = Math.max(0, Math.floor((now.getTime() - then.getTime()) / 1000))
  if (diffSec < 60) return `${diffSec}s ago`
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)} min ago`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`
  return `${Math.floor(diffSec / 86400)}d ago`
}

function outputGeneratedTime(analysis: any): number {
  return analysis?.generated_at ? new Date(analysis.generated_at).getTime() : 0
}

function dayKey(iso: string): string {
  return new Date(iso).toISOString().slice(0, 10)
}

function trendTimestamp(analysis: any): string | null {
  return analysis?.completed_at || analysis?.created_at || analysis?.generated_at || null
}

const CustomTooltip = ({ active, payload, label }: any) => {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-white rounded-lg shadow-dropdown border border-[#E7E3DC] px-3 py-2">
      {label && <p className="text-caption text-[#57534E] mb-1">{label}</p>}
      {payload.map((entry: any, idx: number) => (
        <p key={idx} className="text-body-sm text-[#1C1917] font-medium">
          <span className="inline-block w-2 h-2 rounded-full mr-2" style={{ background: entry.color }} />
          {entry.name}: {Number(entry.value || 0).toLocaleString()}
        </p>
      ))}
    </div>
  )
}

interface ClientRecord { id: string; name: string }
interface AssetRecord { id: string; hostname: string; tenant_id?: string }
interface AlertRecord {
  id: string
  title: string
  description?: string
  severity: string
  status: string
  created_at: string
  asset_id?: string
  client_id?: string
  source_upload_id?: string | null
  source_analysis_id?: string | null
  source_filename?: string | null
  category_key?: string | null
  metric_key?: string | null
  metric_value?: number | null
  metric_unit?: string | null
}
interface EnrichedAsset {
  id: string
  hostname: string
  client_id: string
  client_name: string
  overall_score: number | null
  overall_status: string | null
  generated_at: string | null
  latest_upload_id: string | null
  latest_categories: Record<string, any>
  history: { day: string; score: number; timestamp: string }[]
}
interface ClientRow {
  id: string
  name: string
  systems: number
  healthScore: number | null
  criticalCount: number
  warningCount: number
  lastCheck: string | null
  sparkline: number[]
}

const PERFORMANCE_CATEGORIES = AIX_HEALTH_CATEGORIES.map((category) => ({
  key: category.key,
  label: category.shortLabel,
  description: category.description,
}))

function normalizedAlertSeverity(value?: string | null): 'critical' | 'warning' | 'informational' {
  const v = String(value || '').trim().toLowerCase()
  if (['critical', 'failed', 'failure', 'error', 'severe'].includes(v)) return 'critical'
  if (['warning', 'warn', 'degraded', 'high'].includes(v)) return 'warning'
  return 'informational'
}

function categoryMatches(alertCategory: string | null | undefined, key: string): boolean {
  if (!alertCategory) return false
  return normalizeCategoryKey(alertCategory) === normalizeCategoryKey(key)
}

const REFRESH_STORAGE_KEY = 'baseline_overview_refresh_seconds'
const REFRESH_CHOICES = [
  { seconds: 0, label: 'Off' },
  { seconds: 10, label: '10s' },
  { seconds: 30, label: '30s' },
  { seconds: 60, label: '1m' },
  { seconds: 300, label: '5m' },
] as const

function readRefreshSeconds() {
  try {
    const raw = localStorage.getItem(REFRESH_STORAGE_KEY)
    if (raw == null) return 30
    const seconds = Number(raw)
    if (REFRESH_CHOICES.some((choice) => choice.seconds === seconds)) return seconds
  } catch { /* preference stays at the default */ }
  return 30
}

function useAutoRefresh(onRefresh?: () => void) {
  const [intervalSeconds, setIntervalSecondsState] = useState(readRefreshSeconds)
  const [countdown, setCountdown] = useState(intervalSeconds || 30)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const enabled = intervalSeconds > 0
  const setIntervalSeconds = useCallback((seconds: number) => {
    setIntervalSecondsState(seconds)
    setCountdown(seconds || 30)
    try { localStorage.setItem(REFRESH_STORAGE_KEY, String(seconds)) } catch { /* ignore quota */ }
  }, [])
  const triggerRefresh = useCallback(async () => {
    setIsRefreshing(true)
    await onRefresh?.()
    setIsRefreshing(false)
    setCountdown(intervalSeconds || 30)
  }, [intervalSeconds, onRefresh])
  useEffect(() => {
    if (!enabled) return
    const timer = setInterval(() => {
      setCountdown((c) => {
        if (c <= 1) { void triggerRefresh(); return intervalSeconds }
        return c - 1
      })
    }, 1000)
    return () => clearInterval(timer)
  }, [enabled, intervalSeconds, triggerRefresh])
  return { countdown, isRefreshing, enabled, intervalSeconds, setIntervalSeconds, triggerRefresh }
}

function formatUpdated(updatedAt: number | null, now: number) {
  if (updatedAt == null) return 'Updated just now'
  const seconds = Math.max(0, Math.floor((now - updatedAt) / 1000))
  if (seconds < 5) return 'Updated just now'
  if (seconds < 60) return `Updated ${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `Updated ${minutes}m ago`
  return `Updated ${Math.floor(minutes / 60)}h ago`
}

const Dashboard: FC = () => {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [clients, setClients] = useState<ClientRecord[]>([])
  const [enrichedAssets, setEnrichedAssets] = useState<EnrichedAsset[]>([])
  const [alerts, setAlerts] = useState<AlertRecord[]>([])
  const [selectedClientId, setSelectedClientId] = useState('all')
  const [selectedAssetId, setSelectedAssetId] = useState('all')
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = useState<number | null>(null)
  const loadData = useCallback(async () => {
    setError('')
    try {
      const [clientList, rawAssets, alertItems] = await Promise.all([
        apiFetchAll('/api/v1/clients/').catch(() => [] as ClientRecord[]),
        apiFetchAll('/api/v1/assets/').catch(() => [] as AssetRecord[]),
        apiFetchAll('/api/v1/alerts/').catch(() => [] as AlertRecord[]),
      ])
      const clientMap = Object.fromEntries(clientList.map((c) => [c.id, c.name]))
      const summary = await apiFetch('/api/v1/analysis/estate-summary').catch(() => null)
      const summarised = Array.isArray(summary?.assets) ? summary.assets : null

      const enriched: EnrichedAsset[] = summarised
        ? summarised.map((a: any) => ({
            id: a.id,
            hostname: a.hostname,
            client_id: a.tenant_id || '',
            client_name: a.tenant_id ? (clientMap[a.tenant_id] || 'Unknown Client') : 'Unassigned',
            overall_score: displayedHealthScore(a.overall_score, a.overall_status),
            overall_status: a.overall_status ?? null,
            generated_at: a.generated_at ?? null,
            latest_upload_id: a.upload_id ?? null,
            latest_categories: a.categories || {},
            history: (a.history || []).map((h: any) => ({ day: h.day, score: Number(h.score), timestamp: h.timestamp })),
          }))
        : await Promise.all(rawAssets.map(async (a) => {
        const base = {
          id: a.id,
          hostname: a.hostname,
          client_id: a.tenant_id || '',
          client_name: a.tenant_id ? (clientMap[a.tenant_id] || 'Unknown Client') : 'Unassigned',
        }
        try {
          const analyses = await apiFetch(`/api/v1/analysis/by-asset/${a.id}`)
          const items = analyses?.items || analyses || []
          if (!items.length) return { ...base, overall_score: null, overall_status: null, generated_at: null, latest_upload_id: null, latest_categories: {}, history: [] }
          const sortedDesc = [...items].sort((x: any, y: any) => outputGeneratedTime(y) - outputGeneratedTime(x))
          const latest = sortedDesc[0] as any
          const history = items.filter((it: any) => {
            const ts = trendTimestamp(it)
            return ts && displayedHealthScore(it.overall_health_score, it.overall_status) !== null
          }).map((it: any) => {
            const timestamp = trendTimestamp(it) as string
            return { day: dayKey(timestamp), score: displayedHealthScore(it.overall_health_score, it.overall_status) as number, timestamp }
          })
          let categories: Record<string, any> = {}
          if (latest.upload_id) {
            try {
              const detail = await apiFetch(`/api/v1/analysis/upload/${latest.upload_id}/analysis`)
              categories = detail?.parsed_metrics?.categories || {}
            } catch { /* summary still works if detailed metrics cannot be loaded */ }
          }
          return {
            ...base,
            overall_score: displayedHealthScore(latest.overall_health_score, latest.overall_status),
            overall_status: latest.overall_status ?? null,
            generated_at: latest.generated_at ?? null,
            latest_upload_id: latest.upload_id ?? null,
            latest_categories: categories,
            history,
          }
        } catch {
          return { ...base, overall_score: null, overall_status: null, generated_at: null, latest_upload_id: null, latest_categories: {}, history: [] }
        }
      }))
      setClients(clientList)
      setEnrichedAssets(enriched)
      setAlerts(alertItems)
      setUpdatedAt(Date.now())
    } catch (e: any) {
      setError(e.message || 'Failed to load dashboard data')
    }
  }, [])

  useEffect(() => { setLoading(true); loadData().finally(() => setLoading(false)) }, [loadData])
  const { isRefreshing, intervalSeconds, setIntervalSeconds, triggerRefresh } = useAutoRefresh(loadData)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const refreshLabel = REFRESH_CHOICES.find((choice) => choice.seconds === intervalSeconds)?.label ?? '30s'

  const clientAssets = useMemo(() => selectedClientId === 'all' ? enrichedAssets : enrichedAssets.filter(a => a.client_id === selectedClientId), [enrichedAssets, selectedClientId])
  const filteredAssets = useMemo(() => selectedAssetId === 'all' ? clientAssets : clientAssets.filter(a => a.id === selectedAssetId), [clientAssets, selectedAssetId])
  const filteredAssetIds = useMemo(() => new Set(filteredAssets.map(a => a.id)), [filteredAssets])
  const filteredAlerts = useMemo(() => alerts.filter(a => {
    if (selectedAssetId !== 'all') return a.asset_id === selectedAssetId
    if (selectedClientId !== 'all') return a.client_id === selectedClientId || (!!a.asset_id && filteredAssetIds.has(a.asset_id))
    return true
  }), [alerts, selectedAssetId, selectedClientId, filteredAssetIds])

  const selectionLabel = selectedAssetId !== 'all'
    ? filteredAssets[0]?.hostname || 'Selected system'
    : selectedClientId !== 'all'
      ? clients.find(c => c.id === selectedClientId)?.name || 'Selected client'
      : 'All clients and systems'

  const totalSystems = filteredAssets.length
  const scoredAssets = useMemo(() => filteredAssets.filter(a => a.overall_score !== null), [filteredAssets])
  const estate = useMemo(() => estateHealth(scoredAssets.map(a => a.overall_score)), [scoredAssets])
  const worstHealthScore = estate.worst
  const avgHealthScore = estate.average
  const activeAlerts = useMemo(() => filteredAlerts.filter(a => a.status !== 'resolved' && a.status !== 'superseded'), [filteredAlerts])
  const criticalAlerts = activeAlerts.filter(a => normalizedAlertSeverity(a.severity) === 'critical').length


  const alertBreakdownData = useMemo(() => {
    // Status buckets are exclusive. Acknowledged/resolved are lifecycle states;
    // the remaining active alerts are then grouped by alert severity.
    const unresolvedUnack = filteredAlerts.filter(a => !['resolved', 'acknowledged', 'superseded'].includes(a.status))
    return [
      { name: 'Critical', value: unresolvedUnack.filter(a => normalizedAlertSeverity(a.severity) === 'critical').length, color: '#A15C5C', query: 'severity=critical' },
      { name: 'Moderate', value: unresolvedUnack.filter(a => normalizedAlertSeverity(a.severity) === 'warning').length, color: '#A68445', query: 'severity=warning' },
      { name: 'Informational', value: unresolvedUnack.filter(a => normalizedAlertSeverity(a.severity) === 'informational').length, color: '#6E8298', query: 'severity=informational' },
      { name: 'Acknowledged', value: filteredAlerts.filter(a => a.status === 'acknowledged').length, color: '#8A7352', query: 'status=acknowledged' },
      { name: 'Resolved', value: filteredAlerts.filter(a => a.status === 'resolved').length, color: '#5E8A6A', query: 'status=resolved' },
    ]
  }, [filteredAlerts])
  const alertTotal = alertBreakdownData.reduce((sum, item) => sum + item.value, 0)
  const alertPieData = useMemo(
    () => (alertTotal === 0
      ? [{ name: 'None', value: 1, color: '#E7E5E4' }]
      : alertBreakdownData.filter((item) => item.value > 0)),
    [alertBreakdownData, alertTotal],
  )

  const healthTrend = useMemo(() => {
    const names = [...new Set(filteredAssets.map((asset) => asset.client_name || 'Unassigned'))]
    const byName = new Map(names.map((name) => [name, worstScoreByDay(filteredAssets.filter((asset) => (asset.client_name || 'Unassigned') === name).map((asset) => asset.history))]))
    const days = [...new Set([...byName.values()].flatMap((points) => points.map((point) => point.date)))].sort()
    const data = days.map((day) => {
      const row: Record<string, string | number | null> = { date: day }
      names.forEach((name) => {
        row[name] = byName.get(name)?.find((point) => point.date === day)?.score ?? null
      })
      return row
    })
    const scores = data.flatMap((row) => names.map((name) => row[name])).filter((value): value is number => typeof value === 'number')
    const low = scores.length ? Math.max(0, Math.floor((Math.min(...scores) - 8) / 5) * 5) : 0
    const high = scores.length ? Math.min(100, Math.ceil((Math.max(...scores) + 8) / 5) * 5) : 100
    return { names, data, ticks: weeklyTicks(days), domain: [low, Math.max(high, low + 20)] as [number, number] }
  }, [filteredAssets])

  const categoryChartData = useMemo(() => PERFORMANCE_CATEGORIES.map(category => {
    const counts = { Critical: 0, Moderate: 0, Low: 0, Pass: 0, 'Not assessed': 0 }
    filteredAssets.forEach(asset => {
      const selected = asset.latest_categories?.[category.key]
      const grade = selected
        ? healthGradeFrom(selected.status, selected.display_grade || selected.rulebook_grade || selected.grade)
        : 'not_assessed'
      const label = grade === 'not_assessed' ? 'Not assessed' : HEALTH_GRADE_LABEL[grade]
      counts[label] += 1
    })
    return { category: category.label, key: category.key, ...counts }
  }), [filteredAssets])

  const categoryDetails = useMemo(() => {
    if (!selectedCategory) return []
    return filteredAssets.map(asset => {
      const category = asset.latest_categories?.[selectedCategory]
        || Object.entries(asset.latest_categories || {}).find(([key]) => normalizeCategoryKey(key) === selectedCategory)?.[1]
        || null
      const metrics = Object.entries(category?.metrics || {}).map(([key, value]: [string, any]) => ({
        key,
        label: key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()),
        value: value?.value,
        unit: value?.unit || '',
        severity: value?.severity || category?.status || 'not_assessed',
      }))
      const relatedAlerts = filteredAlerts.filter(a => a.asset_id === asset.id && categoryMatches(a.category_key, selectedCategory))
      return { asset, category, metrics, relatedAlerts }
    })
  }, [selectedCategory, filteredAssets, filteredAlerts])

  const openAlertBucket = (query: string, clientId?: string) => {
    const p = new URLSearchParams(query)
    if (clientId && clientId !== 'all') p.set('client', clientId)
    if (selectedAssetId !== 'all') p.set('asset', selectedAssetId)
    else if (selectedClientId !== 'all') p.set('client', selectedClientId)
    navigate(`/alerts?${p.toString()}`)
  }

  const clientRows: ClientRow[] = useMemo(() => {
    const selectedAssetClientId = selectedAssetId !== 'all' ? enrichedAssets.find(a => a.id === selectedAssetId)?.client_id : null
    const sourceClients = selectedAssetClientId
      ? clients.filter(c => c.id === selectedAssetClientId)
      : selectedClientId === 'all' ? clients : clients.filter(c => c.id === selectedClientId)
    return sourceClients.map(c => {
      const clientSystemAssets = filteredAssets.filter(a => a.client_id === c.id)
      const clientScored = clientSystemAssets.filter(a => a.overall_score !== null)
      const clientAlerts = filteredAlerts.filter(al => al.client_id === c.id || (!!al.asset_id && clientSystemAssets.some(a => a.id === al.asset_id)))
      const sparkline = worstScoreByDay(clientSystemAssets.map(a => a.history)).slice(-4).map(point => point.score)
      return {
        id: c.id,
        name: c.name,
        systems: clientSystemAssets.length,
        healthScore: clientScored.length ? Math.min(...clientScored.map(a => Number(a.overall_score))) : null,
        criticalCount: clientAlerts.filter(a => normalizedAlertSeverity(a.severity) === 'critical' && a.status !== 'resolved' && a.status !== 'superseded').length,
        warningCount: clientAlerts.filter(a => normalizedAlertSeverity(a.severity) === 'warning' && a.status !== 'resolved' && a.status !== 'superseded').length,
        lastCheck: clientSystemAssets.reduce((latest: string | null, a) => !a.generated_at ? latest : (!latest || new Date(a.generated_at).getTime() > new Date(latest).getTime() ? a.generated_at : latest), null),
        sparkline,
      }
    })
  }, [clients, selectedClientId, selectedAssetId, enrichedAssets, filteredAssets, filteredAlerts])

  const alertRows = useMemo(() => {
    const assetMap = Object.fromEntries(enrichedAssets.map(a => [a.id, a]))
    return [...filteredAlerts].filter(a => a.status !== 'resolved' && a.status !== 'superseded').sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()).slice(0, 8).map(a => {
      const asset = a.asset_id ? assetMap[a.asset_id] : undefined
      return { ...a, assetName: asset?.hostname || '-', clientName: asset?.client_name || '-' }
    })
  }, [filteredAlerts, enrichedAssets])

  const clientColumns: Column<ClientRow>[] = [
    { key: 'name', header: 'Client', sortable: true, render: row => <span className="font-semibold text-[#1C1917]">{row.name}</span> },
    { key: 'systems', header: 'Systems', sortable: true, width: '100px', render: row => <span className="tabular-nums">{row.systems}</span> },
    { key: 'healthScore', header: 'Worst score', sortable: true, width: '150px', render: row => row.healthScore === null ? <span className="text-[#6B6560]">No data</span> : <div className="flex items-center gap-2"><span className="font-semibold tabular-nums">{row.healthScore}</span>{row.sparkline.length > 1 && <MiniSparkline data={row.sparkline} />}</div> },
    { key: 'criticalCount', header: 'Critical', sortable: true, width: '105px', render: row => row.criticalCount > 0 ? <button onClick={e => { e.stopPropagation(); openAlertBucket('severity=critical', row.id) }} className="inline-flex px-2 py-0.5 rounded-md bg-[#F3E4E1] text-[#7A534E] text-xs font-medium border border-[#E7D4D0] hover:underline" title="View critical events">{row.criticalCount}</button> : <span className="text-[#6B6560] text-xs">-</span> },
    { key: 'warningCount', header: 'Moderate', sortable: true, width: '120px', render: row => row.warningCount > 0 ? <button onClick={e => { e.stopPropagation(); openAlertBucket('severity=warning', row.id) }} className="inline-flex px-2 py-0.5 rounded-md bg-[#F4EBD7] text-[#7A6848] text-xs font-medium border border-[#E6D7BE] hover:underline" title="View moderate events">{row.warningCount}</button> : <span className="text-[#6B6560] text-xs">-</span> },
    { key: 'lastCheck', header: 'Last Check', sortable: true, width: '125px', render: row => <span className="text-[#57534E] text-caption">{row.lastCheck ? timeAgo(row.lastCheck) : 'Never'}</span> },
    { key: 'actions', header: 'Actions', width: '90px', render: row => <div className="flex justify-start"><Button onClick={e => { e.stopPropagation(); navigate(`/clients/${row.id}`) }} className="h-8 text-xs px-3" variant="outline">View</Button></div> },
  ]
  const alertColumns: Column<typeof alertRows[number]>[] = [
    { key: 'severity', header: 'Severity', sortable: true, width: '115px', render: row => <StatusBadge severity={normalizedAlertSeverity(row.severity)} size="sm" /> },
    { key: 'title', header: 'Event', sortable: true, render: row => <button onClick={() => navigate(`/alerts?event=${row.id}`)} className="text-left text-[#1C1917] hover:text-[#171717] hover:underline truncate max-w-[280px] block" title={row.title}>{row.title}</button> },
    { key: 'clientName', header: 'Client', sortable: true, width: '150px', render: row => <span className="text-[#57534E]">{row.clientName}</span> },
    { key: 'assetName', header: 'System', sortable: true, width: '145px', render: row => <span className="text-[#1C1917]">{row.assetName}</span> },
    { key: 'created_at', header: 'Time', sortable: true, width: '115px', render: row => <span className="text-[#57534E] text-caption">{timeAgo(row.created_at)}</span> },
    { key: 'status', header: 'Status', sortable: true, width: '120px', render: row => <StatusBadge severity={row.status} size="sm" /> },
    { key: 'actions', header: 'Actions', width: '90px', render: row => <div className="flex justify-start"><Button onClick={(event) => { event.stopPropagation(); navigate(`/alerts?event=${row.id}`) }} className="h-8 px-3 text-xs" variant="outline">View</Button></div> },
  ]

  const rankedSystems = [...filteredAssets].sort((a, b) => (a.overall_score ?? 101) - (b.overall_score ?? 101))
  const worstSystem = rankedSystems.find((asset) => asset.overall_score !== null)
  const gradeMix = (['critical', 'moderate', 'low', 'pass'] as const).map((key) => ({
    key,
    label: key === 'critical' ? 'Critical' : key === 'moderate' ? 'Moderate' : key === 'low' ? 'Low' : 'Pass',
    value: filteredAssets.filter((asset) => String(asset.overall_status || '').toLowerCase() === key || (key === 'pass' && String(asset.overall_status || '').toLowerCase() === 'healthy')).length,
  }))
  const gradeTotal = gradeMix.reduce((sum, item) => sum + item.value, 0) || 1

  if (loading) return <div className="flex items-center justify-center h-64"><Loader2 size={32} className="animate-spin text-accent" /></div>

  return (
    <div>
      <PageHeader title="Overview" subtitle={worstSystem ? `${worstSystem.hostname} is the worst system in ${selectionLabel}, at ${worstSystem.overall_score}.` : `No analysed system in ${selectionLabel}.`} actions={
        <div className="flex items-center gap-3">
          <p className="flex items-center gap-1.5 text-[13px] text-[#6B6560]">
            <span className="size-1.5 rounded-full bg-[#A8A29E]" aria-hidden />
            {formatUpdated(updatedAt, now)}
          </p>
          <DropdownMenu>
            <ButtonGroup>
              <Button type="button" aria-label="Refresh" onClick={() => void triggerRefresh()} className="h-8 rounded-lg" variant="outline">
                <RefreshCw size={16} className={isRefreshing ? 'animate-spin-slow' : ''} />
                {intervalSeconds > 0 ? `Refresh · ${refreshLabel}` : 'Refresh'}
              </Button>
              <DropdownMenuTrigger asChild>
                <Button type="button" variant="outline" className="h-8 rounded-lg px-2" aria-label="Refresh interval">
                  <ChevronDown size={14} />
                </Button>
              </DropdownMenuTrigger>
            </ButtonGroup>
            <DropdownMenuContent align="end" className="min-w-[9rem] rounded-lg border border-[#E7E3DC] bg-white p-1 shadow-none">
              <DropdownMenuRadioGroup value={String(intervalSeconds)} onValueChange={(next) => setIntervalSeconds(Number(next))}>
                {REFRESH_CHOICES.map((choice) => (
                  <DropdownMenuRadioItem key={choice.label} value={String(choice.seconds)} className="rounded-md">
                    {choice.label}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      } />

      {error && <div className="mb-5 bg-[#FEF2F2] border border-[#FECACA] text-[#B91C1C] rounded-lg p-3 text-sm">{error}</div>}

      <div className="mb-8 flex flex-col">
        <div className="flex flex-col lg:flex-row lg:items-end gap-4 min-w-0">
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-[#1C1917]">Dashboard scope</p>
            <p className="text-xs text-[#57534E] mt-1">Filter every score, chart, event and table by client and, optionally, a specific system.</p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 min-w-0 w-full lg:w-[560px] lg:max-w-full">
            <label className="block min-w-0 text-xs text-[#57534E]">Client
              <AppSelect className="w-full mt-1" triggerClassName="!w-full" aria-label="Client" value={selectedClientId}
                onValueChange={(v) => { setSelectedClientId(v); setSelectedAssetId('all'); setSelectedCategory(null) }}
                options={[{ value: 'all', label: 'All clients' }, ...clients.map(c => ({ value: c.id, label: c.name }))]} />
            </label>
            <label className="block min-w-0 text-xs text-[#57534E]">System
              <AppSelect className="w-full mt-1" triggerClassName="!w-full" aria-label="System" value={selectedAssetId}
                onValueChange={(v) => { setSelectedAssetId(v); setSelectedCategory(null) }}
                options={[{ value: 'all', label: 'All systems' }, ...clientAssets.map(a => ({ value: a.id, label: a.hostname }))]} />
            </label>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1.6fr)_minmax(280px,0.8fr)] gap-10 mb-10 items-stretch">
        <section className="min-w-0 flex flex-col">
          <div className="mb-3 flex items-end justify-between gap-3">
            <h2 className="text-[15px] font-medium text-[#1C1917] text-balance">Systems that need a person</h2>
            <button type="button" onClick={() => navigate('/assets')} className="group inline-flex items-center gap-1 text-[13px] text-[#57534E] hover:text-[#1C1917]">All systems <ChevronRight size={14} className="text-[#6B6560] group-hover:text-[#1C1917]" /></button>
          </div>
          {rankedSystems.length === 0 ? (
            <p className="border-y border-[#E6E1D6] py-8 text-[14px] text-[#44403C]">No systems in this scope yet. Upload a capture to score the first one.</p>
          ) : (
            <ul className="divide-y divide-[#E6E1D6] border-y border-[#E6E1D6]">
              {rankedSystems.slice(0, 8).map((asset) => (
                <li key={asset.id}>
                  <button type="button" onClick={() => navigate(`/assets/${asset.id}`)} className="group flex w-full items-center gap-4 py-3 text-left">
                    <span className="w-16 shrink-0 text-[24px] font-normal leading-none tracking-tight text-[#1C1917] tabular-nums">{asset.overall_score ?? '-'}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[14px] text-[#1C1917]">{asset.hostname}</span>
                      <span className="block truncate text-[13px] text-[#44403C]">{asset.client_name}</span>
                    </span>
                    <StatusBadge severity={asset.overall_status || 'not_assessed'} size="sm" />
                    <ChevronRight size={16} className="text-[#6B6560] group-hover:text-[#1C1917]" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="grid h-full grid-cols-2 overflow-hidden rounded-[6px] border border-[#E6E1D6] bg-white">
          {[
            ['Systems', String(totalSystems)],
            ['Analysed', `${scoredAssets.length}`],
            ['Worst score', worstHealthScore === null || worstHealthScore === undefined ? '-' : String(worstHealthScore)],
            ['Critical alerts', String(criticalAlerts)],
          ].map(([label, value], index) => (
            <div key={label} className={`border-b border-[#E6E1D6] bg-white px-4 py-4 ${index % 2 === 0 ? 'border-r' : ''}`}>
              <p className="text-[12px] text-[#44403C]">{label}</p>
              <p className="mt-1 text-[28px] font-normal leading-none tracking-tight text-[#1C1917] tabular-nums">{value}</p>
            </div>
          ))}
          <div className="col-span-2 bg-white px-4 py-4">
            <p className="text-[12px] text-[#44403C]">Grade mix{avgHealthScore === null ? '' : `, average ${avgHealthScore}`}</p>
            <div className="mt-3 flex h-2 w-full overflow-hidden rounded-[2px] bg-[#E6E1D6]">
              {gradeMix.map((item) => (
                <div key={item.key} style={{ width: `${(item.value / gradeTotal) * 100}%`, background: item.key === 'critical' ? '#C98984' : item.key === 'moderate' ? '#C4A36A' : item.key === 'low' ? '#8AA0B8' : '#7DAA8C' }} />
              ))}
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {alertBreakdownData.map((item) => (
                <button key={item.name} type="button" onClick={() => openAlertBucket(item.query)} className="group flex items-center justify-between text-left text-[13px] text-[#1C1917]">
                  <span>{item.name}</span>
                  <span className="tabular-nums text-[#44403C]">{item.value}</span>
                </button>
              ))}
            </div>
            {alertPieData.length === 0 && <p className="mt-2 text-[13px] text-[#44403C]">{alertTotal} open alerts</p>}
          </div>
        </section>
      </div>

      <section className="mb-8">
        <div className="mb-3 flex items-end justify-between gap-3">
          <h2 className="text-[15px] font-medium text-[#1C1917]">Category by grade</h2>
          <p className="text-[13px] text-[#44403C]">Systems in each grade. Empty means not assessed.</p>
        </div>
        <table className="sh-table">
          <thead>
            <tr>
              <th>Category</th>
              {['Critical', 'Moderate', 'Low', 'Pass'].map((grade) => <th key={grade} className="w-[12%]">{grade}</th>)}
            </tr>
          </thead>
          <tbody>
            {categoryChartData.filter((row) => row.Critical + row.Moderate + row.Low + row.Pass > 0).map((row) => (
              <tr key={row.key}>
                <td>
                  <button type="button" onClick={() => setSelectedCategory(row.key)} className={selectedCategory === row.key ? 'font-medium text-[#1C1917]' : 'text-[#1C1917]'}>{row.category}</button>
                </td>
                {(['Critical', 'Moderate', 'Low', 'Pass'] as const).map((grade) => (
                  <td key={grade} className="tabular-nums" style={{ background: row[grade] ? GRADE_TINT[grade] : 'transparent' }}>{row[grade] || ''}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {selectedCategory && (
        <div className="sh-card p-5 mb-5">
          <div className="flex items-start justify-between gap-4 mb-4">
            <div><p className="text-base font-semibold text-[#1C1917]">{PERFORMANCE_CATEGORIES.find(c => c.key === selectedCategory)?.label} details</p><p className="text-xs text-[#57534E] mt-1">Latest collected metrics and referenced events for {selectionLabel}.</p></div>
            <button onClick={() => setSelectedCategory(null)} className="p-1.5 rounded-md hover:bg-[#EFEBE4] text-[#57534E]"><X size={16} /></button>
          </div>
          <div className="space-y-4">
            {categoryDetails.map(({ asset, category, metrics, relatedAlerts }) => (
              <div key={asset.id} className="rounded-lg border border-[#E7E3DC] p-4">
                <div className="flex flex-wrap items-center justify-between gap-3 mb-3"><div><button onClick={() => navigate(`/assets/${asset.id}`)} className="text-sm font-semibold text-[#1C1917] hover:text-[#171717]">{asset.hostname}</button><p className="text-[11px] text-[#57534E]">{category?.coverage ? `${category.coverage} coverage` : 'Not collected'}</p></div>{asset.latest_upload_id && <Button onClick={() => navigate(`/upload/${asset.latest_upload_id}/results`)} className="text-xs" variant="ghost">Open analysis</Button>}</div>
                {metrics.length > 0 ? <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2">{metrics.map(metric => <div key={metric.key} className="rounded-md bg-[#F7F5F2] px-3 py-2"><div className="flex items-center justify-between gap-2"><span className="text-xs text-[#57534E]">{metric.label}</span><StatusBadge severity={metric.severity} size="sm" /></div><p className="mt-1 text-sm text-[#1C1917]">{metric.value ?? '-'} {metric.unit}</p></div>)}</div> : <p className="text-xs text-[#6B6560]">No metric logs were collected for this category in the active analysis.</p>}
                {relatedAlerts.length > 0 && <div className="mt-3 pt-3 border-t border-[#EFEBE4]"><p className="text-xs font-semibold text-[#44403C] mb-2">Referenced events</p><div className="space-y-1">{relatedAlerts.map(a => <button key={a.id} onClick={() => navigate(`/alerts?event=${a.id}`)} className="w-full text-left text-xs text-[#57534E] hover:text-[#171717] hover:bg-[#F7F5F2] rounded px-2 py-1.5"><StatusBadge severity={normalizedAlertSeverity(a.severity)} size="sm" /> <span className="ml-2">{a.title}</span></button>)}</div></div>}
              </div>
            ))}
          </div>
        </div>
      )}

      <motion.div variants={cardVariants} initial="hidden" animate="visible" className="mb-8">
        <ContentCard title="Health trend" actions={<span className="text-body-sm text-[#57534E]">Worst score per client, {selectionLabel}</span>}>
          <div className="h-[300px]">{healthTrend.data.length === 0 ? <div className="h-full flex items-center justify-center text-body-sm text-[#44403C]">No analysed output files yet, so there is no trend to draw.</div> : (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={healthTrend.data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="#E6E1D6" vertical={false} />
                <XAxis dataKey="date" ticks={healthTrend.ticks} interval={0} tick={{ fontSize: 12, fill: '#44403C' }} axisLine={{ stroke: '#E6E1D6' }} tickLine={false} tickFormatter={formatTrendDay} />
                <YAxis domain={healthTrend.domain} tick={{ fontSize: 12, fill: '#44403C' }} axisLine={false} tickLine={false} />
                <Tooltip content={<CustomTooltip />} />
                <Legend verticalAlign="top" align="right" iconType="plainline" wrapperStyle={{ fontSize: 12, color: '#44403C', paddingBottom: 8 }} />
                <ReferenceLine y={40} stroke="#C4A8A4" strokeDasharray="3 3" label={{ value: 'Critical', fill: '#7A534E', fontSize: 11 }} />
                <ReferenceLine y={70} stroke="#D4C4A8" strokeDasharray="3 3" label={{ value: 'Moderate', fill: '#7A6848', fontSize: 11 }} />
                {healthTrend.names.map((name, index) => (
                  <Line key={name} type="linear" dataKey={name} name={name} stroke={SERIES_INK[index % SERIES_INK.length]} strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />
                ))}
              </LineChart>
            </ResponsiveContainer>
          )}</div>
        </ContentCard>
      </motion.div>

      <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }} className="mb-6">
        <DataTable columns={clientColumns} data={clientRows} keyExtractor={row => row.id} pageSize={8} sortable toolbar={<><h2 className="text-h3 font-semibold text-[#1C1917]">Client Systems Overview</h2><Button onClick={() => navigate('/clients')} className="text-xs flex items-center gap-1" variant="ghost">View All Clients<ChevronRight size={14} /></Button></>} />
      </motion.div>
      <motion.div initial={{ y: 4 }} animate={{ y: 0 }} transition={{ duration: 0.15 }}>
        <DataTable columns={alertColumns} data={alertRows} keyExtractor={row => row.id} pageSize={6} sortable toolbar={<><h2 className="text-h3 font-semibold text-[#1C1917]">Recent Events</h2><Button onClick={() => navigate('/alerts')} className="text-xs flex items-center gap-1" variant="ghost">View All<ChevronRight size={14} /></Button></>} />
      </motion.div>
    </div>
  )
}

const MiniSparkline: FC<{ data: number[] }> = ({ data }) => {
  const min = Math.min(...data) - 2, max = Math.max(...data) + 2, range = max - min || 1, width = 60, height = 20
  const points = data.map((v, i) => `${(i / (data.length - 1 || 1)) * width},${height - ((v - min) / range) * height}`).join(' ')
  return <svg width={width} height={height} className="overflow-visible"><polyline points={points} fill="none" stroke="#171717" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" /></svg>
}

export default Dashboard
