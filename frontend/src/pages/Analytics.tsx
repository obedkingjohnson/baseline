import { useNavigate } from 'react-router-dom'
import { apiFetch, apiFetchAll } from '@/utils/api'
import { useState, useEffect, useCallback, useMemo } from 'react'
import type { FC } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Building2, ChevronDown, ChevronRight, Info, Loader2,
  Search, Server,
} from 'lucide-react'
import ContentCard from '@/components/ContentCard'
import HealthRing from '@/components/HealthRing'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import ExportMenu, { type ExportFormat } from '@/components/ExportMenu'
import { downloadTablePdf } from '@/lib/download'
import { AIX_HEALTH_CATEGORIES, normalizeCategoryKey } from '@/config/healthCatalog'
import { plausibleCaptureDate } from '@/utils/captureTime'
import { countGradeBuckets, displayedHealthScore, estateHealth, healthGrade, healthGradeFrom, healthGradeLabelFrom, HEALTH_GRADE_COLOR, rulebookGradeTone, worstHealthGrade } from '@/utils/healthSeverity'
import { overviewCards } from '@/utils/overviewCards'
import { Input } from '@/components/ui/input'


interface ClientRecord { id: string; name: string }
interface MetricValue { name?: string; metric_name?: string; value: number | string; unit?: string; severity?: string }
interface MetricGroup { group_name: string; severity?: string; summary?: string; metrics?: MetricValue[]; raw_data?: any }
interface CategoryView { key: string; status: string; coverage: string; metrics: MetricValue[]; findings: any[]; sources: string[]; grade?: string | null }
interface AssetHealthRow {
  id: string; hostname: string; os_version?: string; client_id: string; client_name: string
  overall_score: number | null; overall_status: string | null; generated_at: string | null
  input_kind?: string | null; rulebook_grade?: string | null
  categories: Record<string, CategoryView>; history: { score: number; generated_at: string }[]; findings: any[]
  checks: RuleCheckCard[]
}

interface RuleCheckCard { check_id: string; title?: string; grade: string; reason?: string }

function outputGeneratedTime(analysis: any): number {
  return plausibleCaptureDate(analysis?.generated_at)?.getTime() || 0
}
function timeAgo(dateStr: string): string {
  const date = plausibleCaptureDate(dateStr)
  if (!date) return 'Time unavailable'
  const seconds = Math.floor((Date.now() - date.getTime()) / 1000)
  if (seconds < 60) return `${Math.max(seconds, 0)}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}
function chipClasses(status: string, grade?: string | null): string {
  const bucket = healthGradeFrom(status, grade)
  if (bucket === 'critical') return 'bg-[#F3E4E1] text-[#7A534E] border-[#E7D4D0]'
  if (bucket === 'moderate') return 'bg-[#F4EBD7] text-[#7A6848] border-[#E6D7BE]'
  if (bucket === 'low') return 'bg-[#E4EAF1] text-[#3D5278] border-[#D3DCE6]'
  if (bucket === 'pass') return 'bg-[#E3F0E6] text-[#1F6B45] border-[#D3E4D8]'
  return 'bg-transparent text-[#57534E] border-[#E7E3DC]'
}
function statusClasses(status: string): string {
  const tone = rulebookGradeTone(status)
  if (tone) return `${tone.badge} border-transparent`
  const bucket = healthGrade(status)
  if (bucket === 'critical') return 'bg-[#F3E4E1] text-[#7A534E] border-[#E7D4D0]'
  if (bucket === 'moderate') return 'bg-[#F4EBD7] text-[#7A6848] border-[#E6D7BE]'
  if (bucket === 'low') return 'bg-[#E4EAF1] text-[#3D5278] border-[#D3DCE6]'
  if (bucket === 'pass') return 'bg-[#E3F0E6] text-[#1F6B45] border-[#D3E4D8]'
  return 'bg-slate-50 text-slate-500 border-slate-200'
}
function dotClass(status: string, grade?: string | null): string {
  const tone = rulebookGradeTone(grade || status)
  if (tone) return tone.bar
  const bucket = healthGradeFrom(status, grade)
  if (bucket === 'critical') return 'bg-[#A35D58]'
  if (bucket === 'moderate') return 'bg-[#A6854A]'
  if (bucket === 'low') return 'bg-[#5C7394]'
  if (bucket === 'pass') return 'bg-[#4E8A66]'
  return 'bg-[#C4BFB6]'
}
function shownStatus(status: string, grade?: string | null): string {
  return healthGradeLabelFrom(status, grade, 'Not assessed')
}
function asCheckCards(raw: any): RuleCheckCard[] {
  const rank: Record<string, number> = { Critical: 0, Moderate: 1, Low: 2, Info: 3, Pass: 4 }
  if (!Array.isArray(raw)) return []
  return raw.flatMap((check) => {
    const grade = String(check?.grade || '')
    if (check?.enabled === false || check?.collected === false || !grade || grade === 'Not collected') return []
    const issues = [...(check.issues || [])].filter((item) => item?.interpretation)
    issues.sort((a, b) => (rank[a.grade] ?? 9) - (rank[b.grade] ?? 9))
    const lead = issues.find((item) => item.grade === grade && grade !== 'Pass') || issues.find((item) => item.grade && item.grade !== 'Pass')
    const measured = lead ? [lead.object, lead.attribute, lead.value].filter((part) => part !== undefined && part !== null && part !== '').join(' ') : ''
    const fallback = lead
      ? (measured ? `${measured}. ${lead.interpretation}` : String(lead.interpretation))
      : (grade === 'Pass' ? 'Within the healthy range.' : grade === 'Info' ? 'Recorded for information. It does not change the score.' : '')
    const reason = String(check.reason || fallback).replaceAll(' - ', ', ').replaceAll('-', ', ')
    return [{ check_id: String(check.check_id || ''), title: check.title || '', grade, reason }]
  }).sort((a, b) => (rank[a.grade] ?? 9) - (rank[b.grade] ?? 9))
}
function normalizeDetail(detail: any): { categories: Record<string, CategoryView>; findings: any[] } {
  const categories: Record<string, CategoryView> = {}
  const payloadCategories = detail?.parsed_metrics?.categories || detail?.categories
  if (payloadCategories && typeof payloadCategories === 'object' && !Array.isArray(payloadCategories)) {
    Object.entries(payloadCategories).forEach(([key, raw]: [string, any]) => {
      const metricObj = raw?.metrics || {}
      const metrics = Array.isArray(metricObj)
        ? metricObj
        : Object.entries(metricObj).map(([name, value]: [string, any]) => ({
            metric_name: name,
            name: name.replaceAll('_', ' '),
            value: value?.value ?? value,
            unit: value?.unit || '',
            severity: value?.severity || raw?.status || 'not_assessed',
          }))
      categories[normalizeCategoryKey(key)] = {
        key: normalizeCategoryKey(key), status: String(raw?.status || 'not_assessed'), coverage: raw?.coverage || (metrics.length ? 'partial' : 'none'),
        metrics, findings: raw?.findings || [], sources: raw?.sources || [], grade: raw?.rulebook_grade || null,
      }
    })
  } else {
    const groups: MetricGroup[] = detail?.parsed_metrics?.groups || []
    groups.forEach((g) => {
      const key = normalizeCategoryKey(g.group_name)
      categories[key] = {
        key, status: g.severity ? String(g.severity) : 'not_assessed', coverage: g.metrics?.length || g.raw_data ? 'partial' : 'none',
        metrics: g.metrics || [], findings: [], sources: [],
      }
    })
  }
  return { categories, findings: detail?.findings || detail?.health_checks || [] }
}

const Analytics: FC = () => {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [clients, setClients] = useState<ClientRecord[]>([])
  const [rows, setRows] = useState<AssetHealthRow[]>([])
  const [clientFilter, setClientFilter] = useState('all')
  const [severityFilter, setSeverityFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [assetFilter, setAssetFilter] = useState('all')
  const [systemTypeFilter, setSystemTypeFilter] = useState('all')
  const navigate = useNavigate()
  const [expandedClients, setExpandedClients] = useState<Set<string>>(new Set())
  const [expandedAsset, setExpandedAsset] = useState<string | null>(null)
  const [showScoringInfo, setShowScoringInfo] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [clientList, assets] = await Promise.all([
        apiFetchAll('/api/v1/clients/').catch(() => [] as ClientRecord[]),
        apiFetchAll('/api/v1/assets/').catch(() => [] as any[]),
      ])
      const clientMap = Object.fromEntries(clientList.map(c => [c.id, c.name]))
      const summary = await apiFetch('/api/v1/analysis/estate-summary').catch(() => null)
      const summarised = Array.isArray(summary?.assets) ? summary.assets : null
      const enriched = summarised
        ? summarised.map((a: any): AssetHealthRow => {
            const normalized = normalizeDetail({ parsed_metrics: { categories: a.categories }, health_checks: a.findings })
            return {
              id: a.id, hostname: a.hostname, os_version: a.os_version, client_id: a.tenant_id || '',
              client_name: clientMap[a.tenant_id] || 'Unassigned',
              overall_score: displayedHealthScore(a.overall_score, a.overall_status),
              input_kind: a.input_kind ?? null,
              rulebook_grade: a.rulebook_grade ?? null,
              overall_status: a.overall_status ?? null,
              generated_at: a.generated_at ?? null,
              checks: asCheckCards(a.checks),
              ...normalized,
              history: (a.history || []).filter((h: any) => h.score !== null && h.score !== undefined).map((h: any) => ({ score: h.score, generated_at: h.timestamp })),
            }
          })
        : await Promise.all(assets.map(async (a): Promise<AssetHealthRow> => {
        const base = { id: a.id, hostname: a.hostname, os_version: a.os_version, client_id: a.tenant_id || '', client_name: clientMap[a.tenant_id] || 'Unassigned' }
        try {
          const analyses = await apiFetch(`/api/v1/analysis/by-asset/${a.id}`)
          const items = analyses?.items || []
          if (!items.length) return { ...base, overall_score: null, overall_status: null, generated_at: null, categories: {}, history: [], findings: [], checks: [] }
          const latest = [...items].sort((x: any, y: any) => outputGeneratedTime(y) - outputGeneratedTime(x))[0]
          const history = [...items].sort((x: any, y: any) => outputGeneratedTime(x) - outputGeneratedTime(y)).slice(-8).flatMap((it: any) => {
            const score = displayedHealthScore(it.overall_health_score, it.overall_status)
            return score === null ? [] : [{ score, generated_at: it.generated_at }]
          })
          let normalized = { categories: {} as Record<string, CategoryView>, findings: [] as any[] }
          let checks: RuleCheckCard[] = []
          try {
            const detail = await apiFetch(`/api/v1/analysis/upload/${latest.upload_id}/analysis`)
            normalized = normalizeDetail(detail)
            checks = asCheckCards(detail?.parsed_metrics?.assessment?.checks)
          } catch { /* summary still useful */ }
          return { ...base, overall_score: displayedHealthScore(latest.overall_health_score, latest.overall_status), overall_status: latest.overall_status ?? null, rulebook_grade: latest.rulebook_grade ?? null, generated_at: latest.generated_at ?? null, ...normalized, history, checks }
        } catch {
          return { ...base, overall_score: null, overall_status: null, generated_at: null, categories: {}, history: [], findings: [], checks: [] }
        }
      }))
      setClients(clientList); setRows(enriched)
      setExpandedClients(new Set(clientList.map(c => c.id)))
    } catch (e: any) { setError(e.message || 'Failed to load analytics data') }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const systemTypes = useMemo(() => [...new Set(rows.map(r => r.os_version).filter(Boolean))] as string[], [rows])
  const filtered = useMemo(() => rows.filter(r => {
    if (clientFilter !== 'all' && r.client_id !== clientFilter) return false
    if (assetFilter !== 'all' && r.id !== assetFilter) return false
    if (systemTypeFilter !== 'all' && (r.os_version || '') !== systemTypeFilter) return false
    if (severityFilter !== 'all' && healthGradeFrom(r.overall_status, r.rulebook_grade) !== severityFilter) return false
    if (search && !`${r.hostname} ${r.os_version || ''} ${r.client_name}`.toLowerCase().includes(search.toLowerCase())) return false
    return true
  }), [rows, clientFilter, assetFilter, systemTypeFilter, severityFilter, search])

  const grouped = useMemo(() => {
    const map = new Map<string, AssetHealthRow[]>()
    filtered.forEach(r => { const list = map.get(r.client_id) || []; list.push(r); map.set(r.client_id, list) })
    return [...map.entries()].map(([clientId, assets]) => ({ clientId, clientName: assets[0]?.client_name || 'Unassigned', assets }))
  }, [filtered])

  const scored = filtered.filter(r => r.overall_score !== null)
  const estate = estateHealth(scored.map(r => r.overall_score))
  const aggregate = estate.worst
  const buckets = countGradeBuckets(filtered.map(r => ({ status: r.overall_status, grade: r.rulebook_grade, scored: r.overall_score !== null })))
  const aggregateSeverity = scored.length ? worstHealthGrade(scored.map(r => healthGradeFrom(r.overall_status, r.rulebook_grade))) : 'pass'
  const distribution = [
    { name: 'Critical', count: buckets.critical, color: HEALTH_GRADE_COLOR.critical },
    { name: 'Moderate', count: buckets.moderate, color: HEALTH_GRADE_COLOR.moderate },
    { name: 'Low', count: buckets.low, color: HEALTH_GRADE_COLOR.low },
    { name: 'Pass', count: buckets.pass, color: HEALTH_GRADE_COLOR.pass },
  ]

  const breachText = (r: AssetHealthRow) => AIX_HEALTH_CATEGORIES.flatMap(cat => (r.categories[cat.key]?.metrics || []).filter(m => ['critical', 'moderate', 'low', 'warning'].includes(healthGrade(m.severity))).map(m => `${cat.shortLabel} ${m.name || m.metric_name}: ${m.value}${m.unit ? ' ' + m.unit : ''} (${healthGradeLabelFrom(m.severity)})`)).join(' | ')
  const findingText = (r: AssetHealthRow) => r.findings.map((f: any) => f.message || f.description || f.check_name).filter(Boolean).join(' | ')
  const categoryCell = (r: AssetHealthRow, key: string) => healthGradeLabelFrom(r.categories[key]?.status, r.categories[key]?.grade, 'Not assessed')
  const handleExportCSV = () => {
    const headers = ['Client','Asset','System Type',...AIX_HEALTH_CATEGORIES.map(c => c.label),'Overall','Last Check','Moderate, low and critical metrics','Findings']
    const values = filtered.map(r => [r.client_name, r.hostname, r.os_version || '', ...AIX_HEALTH_CATEGORIES.map(c => categoryCell(r, c.key)), r.overall_score ?? '', r.generated_at || '', breachText(r), findingText(r)])
    const csv = [headers, ...values].map(row => row.map(v => `"${String(v).replaceAll('"','""')}"`).join(',')).join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' })); const a = document.createElement('a'); a.href = url; a.download = `health-analytics-${new Date().toISOString().slice(0,10)}.csv`; a.click(); URL.revokeObjectURL(url)
  }

  // Same rows as the CSV, rendered by report-service as a branded PDF. Short
  // category labels keep the 16 category columns readable on one page.
  const handleExportPDF = async () => {
    const columns = ['Client','Asset','System Type',...AIX_HEALTH_CATEGORIES.map(c => c.shortLabel),'Overall','Last Check','Moderate, low and critical metrics','Findings']
    const rows = filtered.map(r => [r.client_name, r.hostname, r.os_version || '', ...AIX_HEALTH_CATEGORIES.map(c => categoryCell(r, c.key)), r.overall_score ?? '', r.generated_at ? new Date(r.generated_at).toLocaleString('en-GB') : '', breachText(r), findingText(r)])
    const filters = [
      clientFilter !== 'all' ? `Client: ${clients.find(c => c.id === clientFilter)?.name || clientFilter}` : '',
      severityFilter !== 'all' ? `State: ${severityFilter.charAt(0).toUpperCase()}${severityFilter.slice(1)}` : '',
      search ? `Search: "${search}"` : '',
    ].filter(Boolean).join(', ')
    await downloadTablePdf({
      kind: 'analytics', columns, rows, filters,
      scope: clientFilter !== 'all' ? (clients.find(c => c.id === clientFilter)?.name || '') : 'All clients',
      summary: [
        { label: 'Assets', value: filtered.length },
        { label: 'Worst score', value: aggregate ?? '-' },
        { label: 'Pass', value: buckets.pass },
        { label: 'Low', value: buckets.low },
        { label: 'Moderate', value: buckets.moderate },
        { label: 'Critical', value: buckets.critical },
      ],
    }, `health-analytics-${new Date().toISOString().slice(0,10)}.pdf`)
  }

  const handleExport = (format: ExportFormat) => format === 'pdf' ? handleExportPDF() : handleExportCSV()

  if (loading) return <div className="flex items-center justify-center h-64"><Loader2 size={32} className="animate-spin text-accent" /></div>

  return <div>
    <PageHeader title="Health Analytics" subtitle="Cross-client health visibility across all system metric categories" actions={<ExportMenu label="Export analytics" onExport={handleExport} onError={setError} />} />
    {error && <div className="mb-6 bg-red-50 border border-red-200 text-red-700 rounded-lg p-3 text-sm">{error}</div>}

    <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-5 mb-6">
      <div className="sh-card p-5">
        <div className="flex flex-wrap gap-4 items-center">
          <div className="relative flex-1 min-w-[220px]"><Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"/><Input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search asset, client or system type" className="w-full pl-9"/></div>
          <div className="min-w-[220px] max-w-[20rem] shrink-0"><AppSelect className="w-full" triggerClassName="!w-full" aria-label="Filter by client" value={clientFilter} onValueChange={setClientFilter}
            options={[{ value: 'all', label: 'All clients' }, ...clients.map(c => ({ value: c.id, label: c.name }))]} /></div>
          <AppSelect aria-label="Filter by asset" value={assetFilter} onValueChange={setAssetFilter}
            options={[{ value: 'all', label: 'All assets' }, ...rows.filter(r => clientFilter === 'all' || r.client_id === clientFilter).map(r => ({ value: r.id, label: r.hostname }))]} />
          <AppSelect aria-label="Filter by system type" value={systemTypeFilter} onValueChange={setSystemTypeFilter}
            options={[{ value: 'all', label: 'All system types' }, ...systemTypes.map(t => ({ value: t, label: t }))]} />
          <AppSelect aria-label="Filter by state" value={severityFilter} onValueChange={setSeverityFilter}
            options={[
              { value: 'all', label: 'All states' }, { value: 'critical', label: 'Critical' },
              { value: 'moderate', label: 'Moderate' }, { value: 'low', label: 'Low' }, { value: 'pass', label: 'Pass' },
            ]} />
        </div>
        <button onClick={()=>setShowScoringInfo(v=>!v)} className="mt-4 inline-flex items-center gap-2 text-sm text-slate-500 hover:text-teal-700"><Info size={15}/>How this page is organised</button>
        <AnimatePresence>{showScoringInfo && <motion.div initial={{height:0,opacity:0}} animate={{height:'auto',opacity:1}} exit={{height:0,opacity:0}} className="overflow-hidden"><div className="mt-3 rounded-xl bg-slate-50 border border-slate-200 p-4 text-sm text-slate-600">Assets are grouped by client. Each asset shows one compact status tile for each of the 16 canonical metric categories plus an overall score. Categories that were not collected stay neutral and do not reduce health. Threshold configuration has moved to the individual Asset page; system-type defaults live in Settings.</div></motion.div>}</AnimatePresence>
      </div>
      <div className="sh-card flex items-center gap-4 p-4">{aggregate === null ? <div className="flex aspect-square shrink-0 items-center justify-center rounded-full border-[7px] border-[#EFEBE4] text-lg text-[#6B6560]" style={{ width: 82, height: 82 }}>-</div> : <HealthRing score={aggregate} severity={aggregateSeverity} size={82} strokeWidth={7}/>}<div className="min-w-0"><div className="text-overline text-slate-500">Worst filtered score</div><div className="text-h2 text-slate-800">{aggregate ?? '-'}<span className="text-sm text-slate-400"> / 100</span></div><div className="text-xs text-slate-500 mt-1">{buckets.pass} pass · {buckets.low} low · {buckets.moderate} moderate · {buckets.critical} critical{estate.average !== null ? ` · average ${estate.average}` : ''}</div></div></div>
    </div>

    <ContentCard title="System Health Overview" actions={<span className="text-xs text-slate-500">16 categories + overall · grouped by client</span>}>
      <div className="space-y-4">
        {grouped.length === 0 && <div className="py-12 text-center text-slate-500">No assets match the selected filters.</div>}
        {grouped.map(group => {
          const open = expandedClients.has(group.clientId)
          const clientEstate = estateHealth(group.assets.map(a => a.overall_score))
          return <div key={group.clientId} className="rounded-xl border border-slate-200 overflow-hidden bg-white">
            <button className="w-full px-5 py-4 flex items-center gap-3 hover:bg-slate-50" onClick={()=>setExpandedClients(prev=>{const n=new Set(prev); if(n.has(group.clientId)) n.delete(group.clientId); else n.add(group.clientId); return n})}>
              <div className="w-9 h-9 rounded-lg bg-teal-50 text-teal-700 flex items-center justify-center"><Building2 size={17}/></div>
              <div className="text-left flex-1"><div className="font-semibold text-slate-800">{group.clientName}</div><div className="text-xs text-slate-500">{group.assets.length} asset{group.assets.length!==1?'s':''}</div></div>
              <div className="text-right mr-2"><div className="text-xs text-slate-400">Worst score</div><div className="font-semibold text-slate-700">{clientEstate.worst ?? '-'}</div><div className="text-[10px] text-slate-400">Average {clientEstate.average ?? '-'}</div></div>
              <ChevronDown size={17} className={`text-slate-400 transition-transform ${open?'rotate-180':''}`}/>
            </button>
            <AnimatePresence>{open && <motion.div initial={{height:0,opacity:0}} animate={{height:'auto',opacity:1}} exit={{height:0,opacity:0}} className="overflow-hidden">
              <div className="border-t border-slate-100 divide-y divide-slate-100">
                {group.assets.map(asset => <AssetHealthStrip key={asset.id} row={asset} expanded={expandedAsset===asset.id} onToggle={()=>setExpandedAsset(expandedAsset===asset.id?null:asset.id)} onOpenCategory={(key)=>navigate(`/assets/${asset.id}?tab=performance&category=${encodeURIComponent(key)}`)}/>) }
              </div>
            </motion.div>}</AnimatePresence>
          </div>
        })}
      </div>
    </ContentCard>

    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 mt-6 items-stretch">
      <ContentCard className="flex h-full flex-col" contentClassName="flex min-h-0 flex-1 flex-col" title="Estate health distribution">
        <div className="flex flex-col items-stretch justify-start gap-3">
          {distribution.map((row) => {
            const peak = Math.max(...distribution.map((item) => item.count), 1)
            return (
              <div key={row.name} className="grid grid-cols-[88px_minmax(0,1fr)_28px] items-center gap-3">
                <span className="text-[13px] text-[#1C1917]">{row.name}</span>
                <span className="h-2 overflow-hidden rounded-[2px] bg-[#E6E1D6]">
                  <span className="block h-2 rounded-[2px]" style={{ width: `${row.count ? Math.max(8, (row.count / peak) * 100) : 0}%`, background: row.color }} />
                </span>
                <span className="text-right text-[13px] tabular-nums text-[#44403C]">{row.count}</span>
              </div>
            )
          })}
        </div>
      </ContentCard>
      <ContentCard className="h-full" title="Coverage summary">{(() => {
        const rows = AIX_HEALTH_CATEGORIES.map((cat) => {
          const withData = filtered.filter((asset) => asset.categories[cat.key] && asset.categories[cat.key].coverage !== 'none').length
          const pct = filtered.length ? Math.round(withData / filtered.length * 100) : 0
          return { key: cat.key, label: cat.shortLabel, pct }
        })
        const shown = rows.filter((row) => row.pct > 0)
        const quiet = rows.length - shown.length
        return (
          <div>
            <div className="grid grid-cols-2 gap-3">
              {shown.map((row) => (
                <div key={row.key} className="rounded-lg border border-[#E6E1D6] p-3">
                  <div className="flex justify-between gap-2"><span className="text-[13px] text-[#1C1917]">{row.label}</span><span className="text-[13px] tabular-nums text-[#44403C]">{row.pct}%</span></div>
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#E6E1D6]"><div className="h-full rounded-full bg-[#171717]" style={{ width: `${row.pct}%` }} /></div>
                </div>
              ))}
            </div>
            {quiet > 0 && <p className="mt-3 text-[13px] text-[#44403C]">{quiet} categories were not collected on these systems.</p>}
          </div>
        )
      })()}</ContentCard>
    </div>
  </div>
}

const AssetHealthStrip: FC<{row: AssetHealthRow; expanded: boolean; onToggle:()=>void; onOpenCategory:(key:string)=>void}> = ({row, expanded, onToggle}) => {
  return <div>
    <button onClick={onToggle} className="group w-full px-4 py-4 text-left hover:bg-slate-50/70 transition-colors">
      <div className="flex items-center gap-3">
        <div className="w-[190px] shrink-0 min-w-0"><div className="flex items-center gap-2"><Server size={15} className="text-slate-400"/><span className="text-sm font-semibold text-slate-800 truncate">{row.hostname}</span></div><div className="text-[11px] text-slate-400 pl-6 mt-0.5">{row.os_version || 'System type unavailable'} · {row.generated_at ? timeAgo(row.generated_at) : 'Never checked'}{row.rulebook_grade ? ` · ${row.rulebook_grade}` : ''}{row.input_kind === 'raw_command_output' ? ' · Raw command output' : ''}</div></div>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
          {AIX_HEALTH_CATEGORIES.flatMap((cat) => {
            const category = row.categories[cat.key]
            const status = category?.status || 'not_assessed'
            const grade = category?.grade
            if (healthGradeFrom(status, grade) === 'not_assessed') return []
            return [<div key={cat.key} title={`${cat.label}: ${shownStatus(status, grade)}`} className={`flex h-6 items-center justify-center gap-1 rounded-md border px-1.5 ${chipClasses(status, grade)}`}><span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dotClass(status, grade)}`}/><span className="whitespace-nowrap text-[11px] font-medium">{cat.shortLabel}</span></div>]
          })}
          {AIX_HEALTH_CATEGORIES.filter((cat) => healthGradeFrom(row.categories[cat.key]?.status, row.categories[cat.key]?.grade) === 'not_assessed').length > 0 && (
            <span className="px-1 text-[12px] text-[#6B6560]">{AIX_HEALTH_CATEGORIES.filter((cat) => healthGradeFrom(row.categories[cat.key]?.status, row.categories[cat.key]?.grade) === 'not_assessed').length} not collected</span>
          )}
        </div>
        <div className="w-[94px] shrink-0 flex justify-end items-center gap-2">{row.overall_score===null?<span className="text-sm text-slate-400">-</span>:<HealthRing score={row.overall_score} severity={healthGradeFrom(row.overall_status, row.rulebook_grade)} size={64} strokeWidth={5}/>}<ChevronRight size={16} className={`text-slate-400 transition-transform group-hover:text-[#1C1917] ${expanded?'rotate-90':''}`}/></div>
      </div>
    </button>
    <AnimatePresence>{expanded && <motion.div initial={{height:0,opacity:0}} animate={{height:'auto',opacity:1}} exit={{height:0,opacity:0}} className="overflow-hidden"><div className="px-5 pb-5 bg-slate-50/70 border-t border-slate-100">{(() => { const cards = overviewCards({ checks: row.checks, categories: row.categories, findings: row.findings, labels: Object.fromEntries(AIX_HEALTH_CATEGORIES.map(cat => [cat.key, cat.label])) }); return cards.length === 0 ? <p className="pt-4 text-sm text-slate-500">Nothing was assessed for this asset.</p> : <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 pt-4 items-stretch">{cards.map(card => <CheckDetailCard key={card.id} check={{ check_id: '', title: card.title, grade: card.grade, reason: card.reason }} />)}</div> })()}</div></motion.div>}</AnimatePresence>
  </div>
}

const CheckDetailCard: FC<{ check: RuleCheckCard }> = ({ check }) => {
  const tone = rulebookGradeTone(check.grade)
  const badge = tone?.badge || statusClasses(check.grade)
  const label = tone?.label || healthGradeLabelFrom(check.grade)
  return <div className="flex h-full flex-col rounded-xl border border-slate-200 bg-white p-4 text-left">
    <div className="flex items-start justify-between gap-2">
      <div className="text-sm font-semibold text-slate-800">{[check.check_id, check.title].filter(Boolean).join(' ')}</div>
      <span className={`shrink-0 rounded-md px-2 py-0.5 text-[10px] font-semibold ${badge}`}>{label}</span>
    </div>
    {check.reason && <p className="mt-2 text-sm text-slate-500">{check.reason}</p>}
  </div>
}

export default Analytics
