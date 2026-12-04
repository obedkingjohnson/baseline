import { apiFetch, apiFetchAll } from '@/utils/api'
import { useState, useEffect, useCallback, useMemo } from 'react'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  Server, Activity, AlertTriangle, RefreshCw, Clock, ChevronRight,
  Upload, Building2, FileText, Bell, Loader2, CheckCircle2, X, Inbox,
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  PieChart, Pie, Cell, AreaChart, Area, Legend,
} from 'recharts'
import MetricCard from '@/components/MetricCard'
import ContentCard from '@/components/ContentCard'
import DataTable from '@/components/DataTable'
import type { Column } from '@/components/DataTable'
import StatusBadge from '@/components/StatusBadge'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import { useAuth } from '@/contexts/AuthContext'
import { AIX_HEALTH_CATEGORIES, normalizeCategoryKey } from '@/config/healthCatalog'
import { displayedHealthScore, estateHealth, healthGradeFrom, HEALTH_GRADE_LABEL, worstScoreByDay } from '@/utils/healthSeverity'
import { Button } from '@/components/ui/button'


const cardVariants = {
  hidden: { opacity: 0, y: 16 },
  visible: (i: number) => ({
    opacity: 1, y: 0,
    transition: { delay: i * 0.06, duration: 0.25, ease: [0.4, 0, 0.2, 1] as [number, number, number, number] },
  }),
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
    <div className="bg-white rounded-lg shadow-dropdown border border-[#E2E8F0] px-3 py-2">
      {label && <p className="text-caption text-[#64748B] mb-1">{label}</p>}
      {payload.map((entry: any, idx: number) => (
        <p key={idx} className="text-body-sm text-[#1E293B] font-medium">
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

function useAutoRefresh(intervalSeconds = 30, onRefresh?: () => void) {
  const [countdown, setCountdown] = useState(intervalSeconds)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [enabled, setEnabled] = useState(true)
  const triggerRefresh = useCallback(async () => {
    setIsRefreshing(true)
    await onRefresh?.()
    setIsRefreshing(false)
    setCountdown(intervalSeconds)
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
  return { countdown, isRefreshing, enabled, setEnabled, triggerRefresh }
}

const Dashboard: FC = () => {
  const navigate = useNavigate()
  const { user } = useAuth()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [clients, setClients] = useState<ClientRecord[]>([])
  const [enrichedAssets, setEnrichedAssets] = useState<EnrichedAsset[]>([])
  const [alerts, setAlerts] = useState<AlertRecord[]>([])
  const [selectedClientId, setSelectedClientId] = useState('all')
  const [selectedAssetId, setSelectedAssetId] = useState('all')
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null)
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
    } catch (e: any) {
      setError(e.message || 'Failed to load dashboard data')
    }
  }, [])

  useEffect(() => { setLoading(true); loadData().finally(() => setLoading(false)) }, [loadData])
  const { countdown, isRefreshing, enabled, setEnabled, triggerRefresh } = useAutoRefresh(30, loadData)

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
      { name: 'Critical', value: unresolvedUnack.filter(a => normalizedAlertSeverity(a.severity) === 'critical').length, color: '#EF4444', query: 'severity=critical' },
      { name: 'Moderate', value: unresolvedUnack.filter(a => normalizedAlertSeverity(a.severity) === 'warning').length, color: '#F59E0B', query: 'severity=warning' },
      { name: 'Informational', value: unresolvedUnack.filter(a => normalizedAlertSeverity(a.severity) === 'informational').length, color: '#3B82F6', query: 'severity=informational' },
      { name: 'Acknowledged', value: filteredAlerts.filter(a => a.status === 'acknowledged').length, color: '#8B5CF6', query: 'status=acknowledged' },
      { name: 'Resolved', value: filteredAlerts.filter(a => a.status === 'resolved').length, color: '#10B981', query: 'status=resolved' },
    ]
  }, [filteredAlerts])
  const alertPieData = useMemo(() => alertBreakdownData.filter(x => x.value > 0), [alertBreakdownData])

  const healthTrendData = useMemo(() => worstScoreByDay(filteredAssets.map(a => a.history)), [filteredAssets])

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
    { key: 'name', header: 'Client', sortable: true, render: row => <span className="font-semibold text-[#1E293B]">{row.name}</span> },
    { key: 'systems', header: 'Systems', sortable: true, width: '100px', render: row => <span className="tabular-nums">{row.systems}</span> },
    { key: 'healthScore', header: 'Worst score', sortable: true, width: '150px', render: row => row.healthScore === null ? <span className="text-[#94A3B8]">No data</span> : <div className="flex items-center gap-2"><span className="font-semibold tabular-nums">{row.healthScore}</span>{row.sparkline.length > 1 && <MiniSparkline data={row.sparkline} />}</div> },
    { key: 'criticalCount', header: 'Critical', sortable: true, width: '105px', render: row => row.criticalCount > 0 ? <button onClick={e => { e.stopPropagation(); openAlertBucket('severity=critical', row.id) }} className="inline-flex px-2 py-0.5 rounded-md bg-[#FEF2F2] text-[#B91C1C] text-xs font-medium border border-[#FECACA] hover:underline" title="View critical events">{row.criticalCount}</button> : <span className="text-[#94A3B8] text-xs">-</span> },
    { key: 'warningCount', header: 'Moderate', sortable: true, width: '120px', render: row => row.warningCount > 0 ? <button onClick={e => { e.stopPropagation(); openAlertBucket('severity=warning', row.id) }} className="inline-flex px-2 py-0.5 rounded-md bg-[#FEF3C7] text-[#92400E] text-xs font-medium border border-[#FDE68A] hover:underline" title="View moderate events">{row.warningCount}</button> : <span className="text-[#94A3B8] text-xs">-</span> },
    { key: 'lastCheck', header: 'Last Check', sortable: true, width: '125px', render: row => <span className="text-[#64748B] text-caption">{row.lastCheck ? timeAgo(row.lastCheck) : 'Never'}</span> },
    { key: 'actions', header: '', width: '90px', render: row => <Button onClick={e => { e.stopPropagation(); navigate(`/clients/${row.id}`) }} className="text-xs px-3 py-1" variant="outline">View</Button> },
  ]
  const alertColumns: Column<typeof alertRows[number]>[] = [
    { key: 'severity', header: 'Severity', sortable: true, width: '115px', render: row => <StatusBadge severity={normalizedAlertSeverity(row.severity)} size="sm" /> },
    { key: 'title', header: 'Event', sortable: true, render: row => <button onClick={() => navigate(`/alerts?event=${row.id}`)} className="text-left text-[#1E293B] hover:text-[#0D9488] hover:underline truncate max-w-[280px] block" title={row.title}>{row.title}</button> },
    { key: 'clientName', header: 'Client', sortable: true, width: '150px', render: row => <span className="text-[#64748B]">{row.clientName}</span> },
    { key: 'assetName', header: 'System', sortable: true, width: '145px', render: row => <span className="text-[#1E293B]">{row.assetName}</span> },
    { key: 'created_at', header: 'Time', sortable: true, width: '115px', render: row => <span className="text-[#64748B] text-caption">{timeAgo(row.created_at)}</span> },
    { key: 'status', header: 'Status', sortable: true, width: '120px', render: row => <StatusBadge severity={row.status} size="sm" /> },
  ]

  if (loading) return <div className="flex items-center justify-center h-64"><Loader2 size={32} className="animate-spin text-accent" /></div>

  return (
    <div>
      <PageHeader title="Dashboard" subtitle={`System health overview · ${selectionLabel}`} actions={
        <div className="flex items-center gap-2">
          <button onClick={() => setEnabled(!enabled)} className={`h-[38px] flex items-center px-3 rounded-button text-caption font-medium border ${enabled ? 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]' : 'bg-[#F1F5F9] text-[#64748B] border-[#E2E8F0]'}`}>Auto</button>
          <div className="h-[38px] flex items-center gap-2 px-3 bg-white rounded-button border border-[#E2E8F0] text-caption text-[#64748B]">
            {isRefreshing ? <RefreshCw size={14} className="text-accent animate-spin-slow" /> : <Clock size={14} className="text-[#94A3B8]" />}
            <span>{isRefreshing ? 'Refreshing...' : `${countdown}s`}</span>
          </div>
          <Button onClick={triggerRefresh} className="h-[38px] flex items-center gap-2" variant="outline">
            <RefreshCw size={16} className={isRefreshing ? 'animate-spin-slow' : ''} />
            Refresh
          </Button>
        </div>
      } />

      {error && <div className="mb-5 bg-[#FEF2F2] border border-[#FECACA] text-[#B91C1C] rounded-lg p-3 text-sm">{error}</div>}

      <div className="sh-card p-4 mb-6">
        <div className="flex flex-col lg:flex-row lg:items-end gap-4 min-w-0">
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-[#1E293B]">Dashboard scope</p>
            <p className="text-xs text-[#64748B] mt-1">Filter every score, chart, event and table by client and, optionally, a specific system.</p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 min-w-0 w-full lg:w-[560px] lg:max-w-full">
            <label className="block min-w-0 text-xs text-[#64748B]">Client
              <AppSelect className="w-full mt-1" triggerClassName="!w-full" aria-label="Client" value={selectedClientId}
                onValueChange={(v) => { setSelectedClientId(v); setSelectedAssetId('all'); setSelectedCategory(null) }}
                options={[{ value: 'all', label: 'All clients' }, ...clients.map(c => ({ value: c.id, label: c.name }))]} />
            </label>
            <label className="block min-w-0 text-xs text-[#64748B]">System
              <AppSelect className="w-full mt-1" triggerClassName="!w-full" aria-label="System" value={selectedAssetId}
                onValueChange={(v) => { setSelectedAssetId(v); setSelectedCategory(null) }}
                options={[{ value: 'all', label: 'All systems' }, ...clientAssets.map(a => ({ value: a.id, label: a.hostname }))]} />
            </label>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5 mb-6 items-stretch">
        <motion.div custom={0} variants={cardVariants} initial="hidden" animate="visible" className="h-full"><MetricCard className="h-full" label="Total systems" value={totalSystems} icon={Server} iconBgColor="bg-[#ECFDF5]" iconColor="#10B981" /></motion.div>
        <motion.div custom={1} variants={cardVariants} initial="hidden" animate="visible" className="h-full"><MetricCard className="h-full" label="Worst health score" value={worstHealthScore ?? '-'} hint={avgHealthScore === null ? 'No analysed systems' : `Average of ${estate.count} systems: ${avgHealthScore}`} icon={Activity} iconBgColor="bg-[#CCFBF1]" iconColor="#0D9488" /></motion.div>
        <motion.div custom={2} variants={cardVariants} initial="hidden" animate="visible" className="h-full"><MetricCard className="h-full" label="Critical alerts" value={criticalAlerts} icon={AlertTriangle} iconBgColor="bg-[#FEF2F2]" iconColor="#EF4444" /></motion.div>
        <motion.div custom={3} variants={cardVariants} initial="hidden" animate="visible" className="h-full"><MetricCard className="h-full" label="Systems analysed" value={`${scoredAssets.length} / ${totalSystems}`} icon={CheckCircle2} iconBgColor="bg-[#EFF6FF]" iconColor="#3B82F6" /></motion.div>
      </div>

      <div className={`grid grid-cols-1 ${user?.role !== 'READ_ONLY' ? 'lg:grid-cols-2' : ''} gap-5 mb-5 items-stretch`}>
        <motion.div custom={5} variants={cardVariants} initial="hidden" animate="visible" className="h-full flex">
          <ContentCard className="h-full w-full" title="Alert breakdown" actions={<button onClick={() => navigate('/alerts')} className="text-xs text-[#0D9488] hover:underline">View all events</button>}>
            <div className="flex h-[339px] items-center gap-5">
              <div className="relative h-full min-w-0 flex-1">
                {filteredAlerts.length === 0 ? (
                  <div className="flex h-full flex-col items-center justify-center gap-2 text-[#64748B]">
                    <Inbox size={16} className="text-[#94A3B8]" />
                    <p className="text-[13px]">No events</p>
                  </div>
                ) : (
                  <>
                    <ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={alertPieData} cx="50%" cy="50%" innerRadius="60%" outerRadius="80%" paddingAngle={2} dataKey="value" startAngle={90} endAngle={-270} isAnimationActive animationDuration={1000} label={false} labelLine={false}>{alertPieData.map((entry, i) => <Cell key={i} fill={entry.color} stroke="none" />)}</Pie><Tooltip content={<CustomTooltip />} /></PieChart></ResponsiveContainer>
                    <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center"><div className="text-[22px] leading-none font-bold text-[#1E293B]">{filteredAlerts.length}</div><div className="mt-2 text-[11px] text-[#64748B]">Total events</div></div>
                  </>
                )}
              </div>
              <div className="w-[185px] shrink-0 space-y-2">
                {alertBreakdownData.map(item => <button key={item.name} onClick={() => openAlertBucket(item.query)} className="group w-full flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-[#F8FAFC] text-left" title={`View ${item.name.toLowerCase()} events`}><span className="h-2.5 w-2.5 rounded-full shrink-0" style={{ backgroundColor: item.color }} /><span className="text-body-sm text-[#1E293B] flex-1">{item.name}</span><span className="text-xs font-semibold text-[#64748B]">{item.value}</span><ChevronRight size={16} className="text-[#94A3B8] group-hover:text-[#1E293B]" /></button>)}
              </div>
            </div>
          </ContentCard>
        </motion.div>
        {user?.role !== 'READ_ONLY' && <motion.div custom={7} variants={cardVariants} initial="hidden" animate="visible" className="h-full flex"><ContentCard className="h-full w-full" title="Quick actions"><div className="flex flex-col gap-3">{user?.role !== 'AUDITOR' && <QuickActionButton icon={Upload} label="Upload diagnostic output" sublabel="Upload a new output file for analysis" onClick={() => navigate('/upload')} delay={0} />}{user?.role !== 'OPERATOR' && user?.role !== 'AUDITOR' && <QuickActionButton icon={Building2} label="Add new client" sublabel="Register a new client organization" onClick={() => navigate('/clients')} delay={1} />}<QuickActionButton icon={FileText} label="View analytics" sublabel="See detailed health check results" onClick={() => navigate('/analytics')} delay={2} /><QuickActionButton icon={Bell} label="Manage alerts" sublabel="Review and acknowledge active alerts" onClick={() => navigate('/alerts')} delay={3} /></div></ContentCard></motion.div>}
      </div>

      <motion.div custom={4} variants={cardVariants} initial="hidden" animate="visible" className="mb-5">
        <ContentCard title="System Performance Events" actions={<span className="text-body-sm text-[#64748B]">Latest category status, all 16 categories</span>}>
          <div className="h-[250px] mb-5">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={categoryChartData} margin={{ top: 10, right: 8, left: -10, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F1F5F9" />
                <XAxis dataKey="category" interval={0} tick={{ fontSize: 12, fill: '#64748B' }} axisLine={{ stroke: '#E2E8F0' }} tickLine={false} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: '#64748B' }} axisLine={false} tickLine={false} />
                <Tooltip content={<CustomTooltip />} />
                <Legend iconType="circle" iconSize={8} wrapperStyle={{ paddingTop: 14 }} formatter={(value) => <span className="text-body-sm text-[#1E293B]">{value}</span>} />
                <Bar dataKey="Critical" stackId="events" fill="#EF4444" />
                <Bar dataKey="Moderate" stackId="events" fill="#F59E0B" />
                <Bar dataKey="Low" stackId="events" fill="#3B82F6" />
                <Bar dataKey="Pass" stackId="events" fill="#10B981" />
                <Bar dataKey="Not assessed" stackId="events" fill="#CBD5E1" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-2 mt-4">
            {PERFORMANCE_CATEGORIES.map(category => (
              <button key={category.key} onClick={() => setSelectedCategory(category.key)} className={`text-left rounded-lg border p-2 transition-colors ${selectedCategory === category.key ? 'border-[#0D9488] bg-[#F0FDFA]' : 'border-[#E2E8F0] hover:border-[#99F6E4] hover:bg-[#F8FAFC]'}`}>
                <span className="block text-xs font-semibold text-[#1E293B] whitespace-nowrap">{category.label}</span>
                <p className="text-[10px] text-[#64748B] mt-0.5 whitespace-nowrap">View metrics</p>
              </button>
            ))}
          </div>
        </ContentCard>
      </motion.div>

      {selectedCategory && (
        <div className="sh-card p-5 mb-5">
          <div className="flex items-start justify-between gap-4 mb-4">
            <div><p className="text-base font-semibold text-[#1E293B]">{PERFORMANCE_CATEGORIES.find(c => c.key === selectedCategory)?.label} details</p><p className="text-xs text-[#64748B] mt-1">Latest collected metrics and referenced events for {selectionLabel}.</p></div>
            <button onClick={() => setSelectedCategory(null)} className="p-1.5 rounded-md hover:bg-[#F1F5F9] text-[#64748B]"><X size={16} /></button>
          </div>
          <div className="space-y-4">
            {categoryDetails.map(({ asset, category, metrics, relatedAlerts }) => (
              <div key={asset.id} className="rounded-lg border border-[#E2E8F0] p-4">
                <div className="flex flex-wrap items-center justify-between gap-3 mb-3"><div><button onClick={() => navigate(`/assets/${asset.id}`)} className="text-sm font-semibold text-[#1E293B] hover:text-[#0D9488]">{asset.hostname}</button><p className="text-[11px] text-[#64748B]">{category?.coverage ? `${category.coverage} coverage` : 'No data collected for this category'}</p></div>{asset.latest_upload_id && <Button onClick={() => navigate(`/upload/${asset.latest_upload_id}/results`)} className="text-xs" variant="ghost">Open analysis</Button>}</div>
                {metrics.length > 0 ? <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-2">{metrics.map(metric => <div key={metric.key} className="rounded-md bg-[#F8FAFC] px-3 py-2"><div className="flex items-center justify-between gap-2"><span className="text-xs text-[#64748B]">{metric.label}</span><StatusBadge severity={metric.severity} size="sm" /></div><p className="mt-1 text-sm text-[#1E293B]">{metric.value ?? '-'} {metric.unit}</p></div>)}</div> : <p className="text-xs text-[#94A3B8]">No metric logs were collected for this category in the active analysis.</p>}
                {relatedAlerts.length > 0 && <div className="mt-3 pt-3 border-t border-[#F1F5F9]"><p className="text-xs font-semibold text-[#475569] mb-2">Referenced events</p><div className="space-y-1">{relatedAlerts.map(a => <button key={a.id} onClick={() => navigate(`/alerts?event=${a.id}`)} className="w-full text-left text-xs text-[#64748B] hover:text-[#0D9488] hover:bg-[#F8FAFC] rounded px-2 py-1.5"><StatusBadge severity={normalizedAlertSeverity(a.severity)} size="sm" /> <span className="ml-2">{a.title}</span></button>)}</div></div>}
              </div>
            ))}
          </div>
        </div>
      )}

      <motion.div custom={6} variants={cardVariants} initial="hidden" animate="visible" className="mb-8">
        <ContentCard title="Health Trend" actions={<span className="text-body-sm text-[#64748B]">Worst score per day · {selectionLabel}</span>}>
          <div className="h-[285px]">{healthTrendData.length === 0 ? <div className="h-full flex items-center justify-center text-body-sm text-[#64748B]">No active analysed output files yet to build a trend.</div> : <ResponsiveContainer width="100%" height="100%"><AreaChart data={healthTrendData} margin={{ top: 10, right: 10, left: -10, bottom: 0 }}><defs><linearGradient id="areaGradient" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#0D9488" stopOpacity={0.15} /><stop offset="100%" stopColor="#0D9488" stopOpacity={0} /></linearGradient></defs><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F1F5F9" /><XAxis dataKey="date" tick={{ fontSize: 12, fill: '#64748B' }} axisLine={{ stroke: '#E2E8F0' }} tickLine={false} tickFormatter={(v: string) => { const d = new Date(v); return `${d.getMonth() + 1}/${d.getDate()}` }} /><YAxis domain={[0, 100]} tick={{ fontSize: 12, fill: '#64748B' }} axisLine={false} tickLine={false} /><Tooltip content={<CustomTooltip />} /><Area type="monotone" dataKey="score" name="Health Score" stroke="#0D9488" strokeWidth={2} fill="url(#areaGradient)" connectNulls dot={{ r: 4, fill: '#FFFFFF', stroke: '#0D9488', strokeWidth: 2 }} /></AreaChart></ResponsiveContainer>}</div>
        </ContentCard>
      </motion.div>

      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="mb-6">
        <DataTable columns={clientColumns} data={clientRows} keyExtractor={row => row.id} pageSize={8} sortable toolbar={<><h2 className="text-h3 font-semibold text-[#1E293B]">Client Systems Overview</h2><Button onClick={() => navigate('/clients')} className="text-xs flex items-center gap-1" variant="ghost">View All Clients<ChevronRight size={14} /></Button></>} />
      </motion.div>
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
        <DataTable columns={alertColumns} data={alertRows} keyExtractor={row => row.id} pageSize={6} sortable toolbar={<><h2 className="text-h3 font-semibold text-[#1E293B]">Recent Events</h2><Button onClick={() => navigate('/alerts')} className="text-xs flex items-center gap-1" variant="ghost">View All<ChevronRight size={14} /></Button></>} />
      </motion.div>
    </div>
  )
}

const MiniSparkline: FC<{ data: number[] }> = ({ data }) => {
  const min = Math.min(...data) - 2, max = Math.max(...data) + 2, range = max - min || 1, width = 60, height = 20
  const points = data.map((v, i) => `${(i / (data.length - 1 || 1)) * width},${height - ((v - min) / range) * height}`).join(' ')
  return <svg width={width} height={height} className="overflow-visible"><polyline points={points} fill="none" stroke="#0D9488" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" /></svg>
}

interface QuickActionProps { icon: typeof Upload; label: string; sublabel: string; onClick: () => void; delay: number }
const QuickActionButton: FC<QuickActionProps> = ({ icon: Icon, label, sublabel, onClick, delay }) => (
  <motion.button initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.4 + delay * 0.06, duration: 0.25 }} onClick={onClick} className="group flex items-center gap-3 w-full px-4 py-3 rounded-lg text-left hover:bg-[#F8FAFC]">
    <Icon size={16} className="flex-shrink-0 text-[#64748B]" /><div className="flex-1 min-w-0"><div className="text-body text-[#1E293B] font-medium">{label}</div><div className="text-caption text-[#94A3B8]">{sublabel}</div></div><ChevronRight size={16} className="text-[#94A3B8]" />
  </motion.button>
)

export default Dashboard
