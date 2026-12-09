import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiFetch } from '@/utils/api'
import PageHeader from '@/components/PageHeader'
import DataTable, { type Column } from '@/components/DataTable'
import AppSelect from '@/components/AppSelect'
import ClearFiltersLink from '@/components/ClearFiltersLink'
import { Badge } from '@/components/ui/Badge'
import { Input } from '@/components/ui/input'

interface StateRow {
  id: string
  hostname?: string | null
  asset_id: string
  state: string
  last_value?: number | null
  fired_at?: string | null
  resolved_at?: string | null
  acked_at?: string | null
}

function when(value?: string | null) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '-'
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export default function MetricHistory() {
  const navigate = useNavigate()
  const [rows, setRows] = useState<StateRow[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [state, setState] = useState('all')

  const load = (next = state) => {
    setLoading(true)
    const query = next === 'all' ? '' : `?state=${next}`
    apiFetch(`/api/v1/alerts/metric-states${query}`)
      .then((data) => setRows(data.states || []))
      .catch(() => setRows([]))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load('all') }, [])

  const ack = async (id: string) => {
    await apiFetch(`/api/v1/alerts/metric-states/${id}/ack`, { method: 'POST' }).catch(() => {})
    load()
  }

  const filtered = rows.filter((row) => {
    if (search && !`${row.hostname || ''} ${row.asset_id}`.toLowerCase().includes(search.toLowerCase())) return false
    if (state !== 'all' && row.state !== state) return false
    return true
  })
  const filtersActive = Boolean(search || state !== 'all')

  const columns: Column<StateRow>[] = [
    { key: 'host', header: 'Asset', render: (row) => row.hostname || row.asset_id },
    { key: 'state', header: 'State', render: (row) => (
      <Badge variant="outline" className={`border-0 px-2 py-0.5 text-xs font-medium ${row.state === 'firing' ? 'bg-[#F3E4E1] text-[#7A534E]' : 'bg-[#E3F0E6] text-[#1F6B45]'}`}>
        {row.state === 'firing' ? 'Firing' : 'Resolved'}
      </Badge>
    ) },
    { key: 'value', header: 'Value', render: (row) => row.last_value == null ? '-' : String(row.last_value) },
    { key: 'fired', header: 'Fired', render: (row) => when(row.fired_at) },
    { key: 'resolved', header: 'Resolved', render: (row) => when(row.resolved_at) },
    { key: 'ack', header: 'Acknowledged', render: (row) => row.acked_at ? when(row.acked_at) : (
      <button type="button" className="border-0 bg-transparent p-0 text-[13px] text-[#1C1917]" onClick={(event) => { event.stopPropagation(); void ack(row.id) }}>Acknowledge</button>
    ) },
  ]

  return (
    <div className="space-y-8">
      <p className="text-[13px] text-[#57534E]">
        <button type="button" className="border-0 bg-transparent p-0 text-[#57534E]" onClick={() => navigate('/alerts')}>Alerts</button>
        <span> / Alert history</span>
      </p>
      <PageHeader title="Alert history" subtitle="Metric alerts that are firing or have recovered. Acknowledgement uses the same alert record as the rest of Baseline." />
      <DataTable
        columns={columns}
        data={filtered}
        keyExtractor={(row) => row.id}
        isLoading={loading}
        fit
        emptyTitle="No metric alerts yet"
        emptyMessage="History appears here after a rule fires."
        toolbar={(
          <div className="flex min-w-0 w-full flex-wrap items-center gap-2">
            <Input aria-label="Search history" placeholder="Search" value={search} onChange={(event) => setSearch(event.target.value)} className="h-8 w-[12rem] rounded-lg text-[13px]" />
            <div className="w-[8.5rem]">
              <AppSelect size="sm" aria-label="Filter by state" value={state} onValueChange={(value) => { setState(value); load(value) }} options={[
                { value: 'all', label: 'All states' }, { value: 'firing', label: 'Firing' }, { value: 'resolved', label: 'Resolved' },
              ]} />
            </div>
            {filtersActive && <ClearFiltersLink onClick={() => { setSearch(''); setState('all'); load('all') }} />}
          </div>
        )}
      />
    </div>
  )
}
