import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FC, ReactNode } from 'react'
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  Loader2,
  Search,
  ShieldAlert,
  ScrollText,
  UserCheck,
  X,
  Check,
  Lock,
} from 'lucide-react'
import EmptyState from '@/components/EmptyState'
import { format } from 'date-fns'
import PageHeader from '@/components/PageHeader'
import ExportMenu, { type ExportFormat } from '@/components/ExportMenu'
import { downloadTablePdf } from '@/lib/download'
import AppSelect from '@/components/AppSelect'
import ClearFiltersLink from '@/components/ClearFiltersLink'
import { apiFetch } from '@/utils/api'
import { Button } from '@/components/ui/button'
import { DateTimePicker } from '@/components/DateTimePicker'
import { Input } from '@/components/ui/input'



interface AuditRecord {
  id: number
  user_id: string | null
  user_email: string | null
  action: string
  resource_type: string | null
  resource_id: string | null
  tenant_id: string | null
  details: Record<string, unknown> | null
  ip_address: string | null
  user_agent: string | null
  created_at: string
}

interface AuditListResponse {
  items: AuditRecord[]
  total: number
  page: number
  page_size: number
  pages: number
}

interface AuditSummary {
  events_today: number
  active_users_today: number
  destructive_actions: number
  failed_logins: number
}

type SortKey = 'created_at' | 'user_email' | 'action' | 'resource_type' | 'ip_address'
type SortDirection = 'asc' | 'desc'

const PAGE_SIZE = 25

const formatTimestamp = (value: string) => {
  try { return format(new Date(value), 'yyyy-MM-dd HH:mm:ss') } catch { return value }
}

const humanize = (value: string | null | undefined) => {
  if (!value) return '-'
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

const actionTone = (action: string) => {
  switch (action.toLowerCase()) {
    case 'delete': return 'bg-[#FEF2F2] text-[#B91C1C] border-[#FECACA]'
    case 'update': return 'bg-[#FEF3C7] text-[#B45309] border-[#FDE68A]'
    case 'create': return 'bg-[#ECFDF5] text-[#047857] border-[#A7F3D0]'
    case 'login':
    case 'logout':
    case 'mfa_verify': return 'bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]'
    default: return 'bg-[#F7F5F2] text-[#44403C] border-[#E7E3DC]'
  }
}

const StatCard: FC<{
  icon: typeof ScrollText
  label: string
  value: number
  subtext: string
  className: string
}> = ({ label, value, subtext }) => (
    <div className="sh-card flex h-full min-w-0 flex-col p-4">
      <div className="text-[13px] text-[#57534E] truncate">{label}</div>
      <div className="mt-1 text-[22px] font-semibold tabular-nums text-[#1C1917]">{(value ?? 0).toLocaleString()}</div>
      <div className="text-[12px] text-[#57534E] mt-1">{subtext}</div>
    </div>
)

const AuditPage: FC = () => {
  const [logs, setLogs] = useState<AuditRecord[]>([])
  const [summary, setSummary] = useState<AuditSummary>({ events_today: 0, active_users_today: 0, destructive_actions: 0, failed_logins: 0 })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [action, setAction] = useState('all')
  const [resourceType, setResourceType] = useState('all')
  const [userEmail, setUserEmail] = useState('all')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [directoryUsers, setDirectoryUsers] = useState<{ email: string; label: string }[]>([])
  const [knownEmails, setKnownEmails] = useState<string[]>([])
  const [sortKey, setSortKey] = useState<SortKey>('created_at')
  const [sortDirection, setSortDirection] = useState<SortDirection>('desc')
  const [expanded, setExpanded] = useState<Set<number>>(new Set())
  const [copiedId, setCopiedId] = useState<number | null>(null)

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim())
      setPage(1)
    }, 300)
    return () => window.clearTimeout(timer)
  }, [search])

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) })
      if (debouncedSearch) params.set('search', debouncedSearch)
      if (action !== 'all') params.set('action', action)
      if (resourceType !== 'all') params.set('resource_type', resourceType)
      if (userEmail !== 'all') params.set('user_email', userEmail)
      if (dateFrom) params.set('start_date', new Date(`${dateFrom}T00:00:00`).toISOString())
      if (dateTo) params.set('end_date', new Date(`${dateTo}T23:59:59.999`).toISOString())

      const [listData, summaryData] = await Promise.all([
        apiFetch(`/api/v1/audit/?${params.toString()}`) as Promise<AuditListResponse>,
        apiFetch('/api/v1/audit/summary') as Promise<AuditSummary>,
      ])

      setLogs(listData.items || [])
      setTotal(listData.total || 0)
      setPages(listData.pages || 1)
      setSummary(summaryData)
    } catch (e: any) {
      setError(e?.message || 'Failed to load audit logs')
      setLogs([])
      setTotal(0)
      setPages(1)
    } finally {
      setLoading(false)
    }
  }, [page, debouncedSearch, action, resourceType, userEmail, dateFrom, dateTo])

  useEffect(() => { void load() }, [load])

  useEffect(() => {
    let cancelled = false
    apiFetch('/api/v1/users/?page_size=500')
      .then((data) => {
        if (cancelled) return
        const items = Array.isArray(data?.items) ? data.items : []
        setDirectoryUsers(items.flatMap((user: { email?: string; full_name?: string; name?: string }) => {
          const email = String(user?.email || '').trim()
          if (!email) return []
          const label = String(user?.full_name || user?.name || '').trim() || email
          return [{ email, label }]
        }))
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    setKnownEmails((current) => {
      const next = new Set(current)
      let changed = false
      for (const log of logs) {
        const email = log.user_email?.trim()
        if (email && !next.has(email)) {
          next.add(email)
          changed = true
        }
      }
      return changed ? [...next] : current
    })
  }, [logs])

  const resourceTypes = useMemo(
      () => [...new Set(logs.map((l) => l.resource_type).filter(Boolean) as string[])].sort(),
      [logs],
  )

  const userOptions = useMemo(() => {
    const labels = new Map<string, string>()
    for (const email of knownEmails) labels.set(email, email)
    for (const user of directoryUsers) labels.set(user.email, user.label)
    if (userEmail !== 'all') labels.set(userEmail, labels.get(userEmail) || userEmail)
    const options = [...labels.entries()]
      .sort((a, b) => a[1].localeCompare(b[1]))
      .map(([value, label]) => ({ value, label }))
    return [{ value: 'all', label: 'All users' }, ...options]
  }, [knownEmails, directoryUsers, userEmail])

  const displayedLogs = useMemo(() => {
    const copy = [...logs]
    copy.sort((a, b) => {
      const av = String(a[sortKey] ?? '')
      const bv = String(b[sortKey] ?? '')
      const comparison = av.localeCompare(bv)
      return sortDirection === 'asc' ? comparison : -comparison
    })
    return copy
  }, [logs, sortKey, sortDirection])

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setSortDirection((d) => d === 'asc' ? 'desc' : 'asc')
    else {
      setSortKey(key)
      setSortDirection('asc')
    }
  }

  const SortIcon = ({ column }: { column: SortKey }) => {
    if (sortKey !== column) return null
    return sortDirection === 'asc' ? <ChevronUp size={13} /> : <ChevronDown size={13} />
  }

  const clearFilters = () => {
    setAction('all')
    setResourceType('all')
    setUserEmail('all')
    setDateFrom('')
    setDateTo('')
    setSearch('')
    setPage(1)
  }

  const filtersActive = action !== 'all' || resourceType !== 'all' || userEmail !== 'all' || Boolean(dateFrom) || Boolean(dateTo) || search.length > 0

  const exportLogs = () => {
    const headers = ['Timestamp', 'User', 'Action', 'Resource Type', 'Resource ID', 'Tenant', 'IP Address']
    const rows = displayedLogs.map((log) => [
      log.created_at,
      log.user_email || '',
      log.action,
      log.resource_type || '',
      log.resource_id || '',
      log.tenant_id || '',
      log.ip_address || '',
    ])
    const csv = [headers, ...rows]
        .map((row) => row.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(','))
        .join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `audit-logs-${new Date().toISOString().slice(0, 10)}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  // PDF of the same rows as the CSV, rendered by report-service.
  const exportLogsPdf = async () => {
    const filters = [
      action !== 'all' ? `Action: ${humanize(action)}` : '',
      resourceType !== 'all' ? `Resource: ${humanize(resourceType)}` : '',
      userEmail !== 'all' ? `User: ${userEmail}` : '',
      dateFrom ? `From: ${dateFrom}` : '',
      dateTo ? `To: ${dateTo}` : '',
      search ? `Search: "${search}"` : '',
      pages > 1 ? `Page ${page} of ${pages}` : '',
    ].filter(Boolean).join(', ')
    await downloadTablePdf({
      kind: 'audit',
      columns: ['Timestamp', 'User', 'Action', 'Resource Type', 'Resource ID', 'Tenant', 'IP Address'],
      rows: displayedLogs.map((log) => [
        new Date(log.created_at).toLocaleString('en-GB'),
        log.user_email || '',
        log.action,
        log.resource_type || '',
        log.resource_id || '',
        log.tenant_id || '',
        log.ip_address || '',
      ]),
      summary: [{ label: 'Events', value: displayedLogs.length }],
      filters,
    }, `audit-logs-${new Date().toISOString().slice(0, 10)}.pdf`)
  }

  const handleExport = (fmt: ExportFormat) => fmt === 'pdf' ? exportLogsPdf() : exportLogs()

  const toggleExpanded = (id: number) => {
    setExpanded((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const copyJson = async (log: AuditRecord) => {
    await navigator.clipboard.writeText(JSON.stringify(log, null, 2))
    setCopiedId(log.id)
    window.setTimeout(() => setCopiedId(null), 1500)
  }

  return (
      <div className="min-w-0 overflow-x-hidden">
        <PageHeader
            title="Audit Logs"
            subtitle="Review security-sensitive user and system activity"
            actions={<ExportMenu label="Export logs" onExport={handleExport} onError={setError} disabled={!displayedLogs.length} />}
        />

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4 sm:gap-5 mb-6">
          <StatCard icon={ScrollText} label="Events Today" value={summary.events_today} subtext="recorded today" className="bg-[#F4F4F5] text-[#292524]" />
          <StatCard icon={UserCheck} label="Active Users" value={summary.active_users_today} subtext="users active today" className="bg-[#EFF6FF] text-[#1D4ED8]" />
          <StatCard icon={ShieldAlert} label="Destructive Actions" value={summary.destructive_actions} subtext="delete events in retained logs" className="bg-[#FEF2F2] text-[#B91C1C]" />
          <StatCard icon={Lock} label="Failed Logins" value={summary.failed_logins} subtext="authentication failures" className="bg-[#FEF3C7] text-[#B45309]" />
        </div>

        {error && <div className="mb-4 rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-3 text-sm text-[#B91C1C]">{error}</div>}

        <div className="sh-card overflow-hidden">
          <div className="flex flex-wrap items-center gap-2 border-b border-[#E7E3DC] px-4 py-3">
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
              <div className="relative w-full max-w-full shrink-0 sm:w-64">
                <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B6560]" />
                <Input className="h-8 w-full rounded-lg pl-9" placeholder="Search user, resource or IP..." value={search} onChange={(e) => setSearch(e.target.value)} />
                {search && <button type="button" onClick={() => setSearch('')} className="absolute right-3 top-1/2 -translate-y-1/2 border-0 bg-transparent p-0 text-[#6B6560] hover:text-[#44403C]"><X size={15} /></button>}
              </div>
              <div className="w-[9.25rem] max-w-full shrink-0">
                <AppSelect className="w-full" triggerClassName="!w-full" aria-label="Action" value={action}
                  onValueChange={(v) => { setAction(v); setPage(1) }}
                  options={[
                    { value: 'all', label: 'All actions' },
                    ...['login', 'logout', 'create', 'update', 'delete', 'view', 'export', 'mfa_verify'].map((value) => ({ value, label: humanize(value) })),
                  ]} />
              </div>
              <div className="w-[9.75rem] max-w-full shrink-0">
                <AppSelect className="w-full" triggerClassName="!w-full" aria-label="Resource" value={resourceType}
                  onValueChange={(v) => { setResourceType(v); setPage(1) }}
                  options={[
                    { value: 'all', label: 'All resources' },
                    ...resourceTypes.map((value) => ({ value, label: humanize(value) })),
                  ]} />
              </div>
              <div className="w-[9.75rem] max-w-full shrink-0">
                <AppSelect className="w-full" triggerClassName="!w-full" aria-label="User" value={userEmail}
                  onValueChange={(v) => { setUserEmail(v); setPage(1) }}
                  options={userOptions} />
              </div>
              <DateTimePicker className="w-[8.75rem] max-w-full shrink-0" mode="date" aria-label="From" placeholder="From" value={dateFrom} onChange={(value) => { setDateFrom(value); setPage(1) }} />
              <DateTimePicker className="w-[8.75rem] max-w-full shrink-0" mode="date" aria-label="To" placeholder="To" value={dateTo} onChange={(value) => { setDateTo(value); setPage(1) }} />
              {filtersActive && <ClearFiltersLink onClick={clearFilters} />}
            </div>
            <div className="ml-auto shrink-0 text-xs text-[#57534E]">{total.toLocaleString()} event{total === 1 ? '' : 's'}</div>
          </div>
          {loading ? (
              <div className="flex h-56 items-center justify-center"><Loader2 size={28} className="animate-spin text-accent" /></div>
          ) : displayedLogs.length === 0 ? (
              <EmptyState title="No audit events match the current filters." />
          ) : (
              <>
                <div className="w-full overflow-x-auto">
                  <table className="sh-table min-w-[860px]">
                    <thead>
                    <tr>
                      <th className="w-10" />
                      {[
                        ['created_at', 'Timestamp'],
                        ['user_email', 'User'],
                        ['action', 'Action'],
                        ['resource_type', 'Resource'],
                        ['ip_address', 'IP Address'],
                      ].map(([key, label]) => (
                          <th key={key}>
                            <button onClick={() => toggleSort(key as SortKey)} className="inline-flex items-center gap-1 hover:text-[#1C1917]">
                              {label}<SortIcon column={key as SortKey} />
                            </button>
                          </th>
                      ))}
                      <th>Resource ID</th>
                    </tr>
                    </thead>
                    <tbody>
                    {displayedLogs.map((log) => (
                        <FragmentRow key={log.id}>
                          <tr>
                            <td>
                              <button onClick={() => toggleExpanded(log.id)} className="rounded p-1 text-[#57534E] hover:bg-[#E7E3DC]">
                                {expanded.has(log.id) ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                              </button>
                            </td>
                            <td className="whitespace-nowrap text-[#334155]">{formatTimestamp(log.created_at)}</td>
                            <td className="max-w-[230px] truncate" title={log.user_email || 'System'}>{log.user_email || 'System'}</td>
                            <td><span className={`inline-flex rounded-md border px-2 py-1 text-xs font-medium ${actionTone(log.action)}`}>{humanize(log.action)}</span></td>
                            <td className="text-[#44403C]">{humanize(log.resource_type)}</td>
                            <td className="text-[#334155]">{log.ip_address || '-'}</td>
                            <td className="max-w-[220px] truncate text-[#44403C]" title={log.resource_id || ''}>{log.resource_id || '-'}</td>
                          </tr>
                          {expanded.has(log.id) && (
                              <tr className="border-b border-[#E7E3DC] bg-[#FAFBFC]">
                                <td colSpan={7} className="p-0">
                                  <div className="p-4 sm:p-5 grid grid-cols-1 lg:grid-cols-2 gap-4">
                                    <div className="min-w-0">
                                      <div className="text-overline text-[#57534E] mb-2">Event metadata</div>
                                      <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-2 text-xs">
                                        <dt className="text-[#57534E]">Event ID</dt><dd className="text-[#334155]">{log.id}</dd>
                                        <dt className="text-[#57534E]">User ID</dt><dd className="text-[#334155] break-all">{log.user_id || '-'}</dd>
                                        <dt className="text-[#57534E]">Tenant ID</dt><dd className="text-[#334155] break-all">{log.tenant_id || '-'}</dd>
                                      </dl>
                                    </div>
                                    <div className="min-w-0">
                                      <div className="flex items-center justify-between gap-3 mb-2">
                                        <div className="text-overline text-[#57534E]">Details</div>
                                        <button onClick={() => void copyJson(log)} className="text-xs text-[#57534E] hover:text-[#1C1917] flex items-center gap-1">
                                          {copiedId === log.id ? <Check size={13} className="text-[#10B981]" /> : <Copy size={13} />}
                                          {copiedId === log.id ? 'Copied' : 'Copy JSON'}
                                        </button>
                                      </div>
                                      <pre className="max-h-56 overflow-auto rounded-lg border border-[#E7E3DC] bg-white p-3 text-xs text-[#334155] whitespace-pre-wrap break-words">{JSON.stringify(log.details || {}, null, 2)}</pre>
                                    </div>
                                  </div>
                                </td>
                              </tr>
                          )}
                        </FragmentRow>
                    ))}
                    </tbody>
                  </table>
                </div>

                <div className="sh-table-footer">
                  <div className="text-xs text-[#57534E]">Page {page} of {pages}</div>
                  <div className="flex items-center gap-2">
                    <Button disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="px-3 py-2 disabled:opacity-40 flex items-center gap-1" variant="outline"><ChevronLeft size={15} /> Previous</Button>
                    <Button disabled={page >= pages} onClick={() => setPage((p) => Math.min(pages, p + 1))} className="px-3 py-2 disabled:opacity-40 flex items-center gap-1" variant="outline">Next <ChevronRight size={15} /></Button>
                  </div>
                </div>
              </>
          )}
        </div>
      </div>
  )
}

const FragmentRow: FC<{ children: ReactNode }> = ({ children }) => <>{children}</>

export default AuditPage
