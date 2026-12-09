import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search } from 'lucide-react'
import { apiFetch } from '@/utils/api'
import PageHeader from '@/components/PageHeader'
import DataTable, { type Column } from '@/components/DataTable'
import AppSelect from '@/components/AppSelect'
import ClearFiltersLink from '@/components/ClearFiltersLink'
import { Badge } from '@/components/ui/Badge'
import { Input } from '@/components/ui/input'

interface FleetAsset {
  id: string
  hostname: string
  client_id?: string | null
  client_name?: string | null
  online: boolean
  live_enabled: boolean
  last_check_in?: string | null
  cpu_pct?: number | null
  mem_pct?: number | null
  disk_pct?: number | null
  version?: string | null
}

function pct(value?: number | null) {
  return value == null ? '-' : `${Number(value).toFixed(1)}%`
}

function seen(value?: string | null) {
  if (!value) return 'Never'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Never'
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export default function Fleet() {
  const navigate = useNavigate()
  const [rows, setRows] = useState<FleetAsset[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [client, setClient] = useState('all')
  const [status, setStatus] = useState('all')

  useEffect(() => {
    apiFetch('/api/v1/live/fleet')
      .then((data) => setRows(data.assets || []))
      .catch(() => setRows([]))
      .finally(() => setLoading(false))
  }, [])

  const clients = useMemo(() => {
    const map = new Map<string, string>()
    rows.forEach((row) => { if (row.client_id) map.set(row.client_id, row.client_name || row.client_id) })
    return Array.from(map, ([value, label]) => ({ value, label }))
  }, [rows])

  const filtered = rows.filter((row) => {
    if (search && !`${row.hostname} ${row.client_name || ''}`.toLowerCase().includes(search.toLowerCase())) return false
    if (client !== 'all' && row.client_id !== client) return false
    if (status === 'online' && !row.online) return false
    if (status === 'offline' && row.online) return false
    return true
  })
  const filtersActive = Boolean(search || client !== 'all' || status !== 'all')

  const columns: Column<FleetAsset>[] = [
    { key: 'hostname', header: 'Hostname', render: (row) => row.hostname },
    { key: 'client', header: 'Client', render: (row) => row.client_name || 'Unassigned' },
    { key: 'status', header: 'Status', render: (row) => (
      <Badge variant="outline" className={`border-0 px-2 py-0.5 text-xs font-medium ${row.online ? 'bg-[#E3F0E6] text-[#1F6B45]' : 'bg-[#EFEBE4] text-[#57534E]'}`}>
        {row.online ? 'Online' : 'Offline'}
      </Badge>
    ) },
    { key: 'cpu', header: 'CPU', render: (row) => pct(row.cpu_pct) },
    { key: 'mem', header: 'Memory', render: (row) => pct(row.mem_pct) },
    { key: 'disk', header: 'Disk', render: (row) => pct(row.disk_pct) },
    { key: 'seen', header: 'Last seen', render: (row) => seen(row.last_check_in) },
  ]

  return (
    <div>
      <PageHeader title="Fleet" subtitle="Current status of each asset. Live samples appear when monitoring is turned on for that client or asset." />
      <DataTable
        columns={columns}
        data={filtered}
        keyExtractor={(row) => row.id}
        isLoading={loading}
        fit
        emptyTitle="No assets to show"
        emptyMessage="Assets appear here once a client has them. Live values fill in after the agent checks in."
        onRowClick={(row) => navigate(`/assets/${row.id}`)}
        toolbar={(
          <div className="flex min-w-0 w-full flex-wrap items-center gap-2">
            <div className="relative w-[12rem] max-w-full shrink-0">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B6560]" />
              <Input aria-label="Search assets" placeholder="Search" value={search} onChange={(event) => setSearch(event.target.value)} className="h-8 w-full rounded-lg pl-9 text-[13px]" />
            </div>
            <div className="w-[9rem] shrink-0">
              <AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by client" value={client} onValueChange={setClient}
                options={[{ value: 'all', label: 'All clients' }, ...clients]} />
            </div>
            <div className="w-[8rem] shrink-0">
              <AppSelect size="sm" className="w-full" triggerClassName="!w-full" aria-label="Filter by status" value={status} onValueChange={setStatus}
                options={[{ value: 'all', label: 'All status' }, { value: 'online', label: 'Online' }, { value: 'offline', label: 'Offline' }]} />
            </div>
            {filtersActive && <ClearFiltersLink onClick={() => { setSearch(''); setClient('all'); setStatus('all') }} />}
          </div>
        )}
      />
    </div>
  )
}
