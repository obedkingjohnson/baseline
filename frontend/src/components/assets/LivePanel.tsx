import { useEffect, useMemo, useState } from 'react'
import type { FC } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '@/utils/api'
import EmptyState from '@/components/EmptyState'
import { Badge } from '@/components/ui/Badge'

const RANGES = [
  { id: '15m', label: '15m' },
  { id: '1h', label: '1h' },
  { id: '6h', label: '6h' },
  { id: '24h', label: '24h' },
  { id: '7d', label: '7d' },
  { id: '30d', label: '30d' },
  { id: 'custom', label: 'Custom' },
]

const CHARTS = [
  { metric: 'cpu.used_pct', label: 'CPU', unit: '%' },
  { metric: 'mem.used_pct', label: 'Memory', unit: '%' },
  { metric: 'swap.used_pct', label: 'Swap', unit: '%' },
  { metric: 'disk.used_pct', label: 'Disk', unit: '%' },
  { metric: 'load.1m', label: 'Load', unit: '' },
  { metric: 'net.rx_bps', label: 'Network in', unit: 'B/s' },
]

interface Point { time: string; value: number }
interface SeriesBody {
  resolution?: string
  series?: Record<string, Record<string, Point[]>>
  processes?: { name: string; pid: number; cpu_pct: number; mem_pct: number }[]
  from?: string
  to?: string
}

function stamp(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

const ChartCard: FC<{ label: string; unit: string; points: Point[] }> = ({ label, unit, points }) => (
  <div>
    <p className="mb-2 text-[13px] text-[#44403C]">{label}{unit ? ` (${unit})` : ''}</p>
    {points.length === 0 ? (
      <p className="text-[13px] text-[#57534E]">No samples in this range.</p>
    ) : (
      <div className="h-40 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points.map((point) => ({ ...point, label: stamp(point.time) }))}>
            <CartesianGrid stroke="#E7E3DC" vertical={false} />
            <XAxis dataKey="label" tick={{ fill: '#57534E', fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={24} />
            <YAxis tick={{ fill: '#57534E', fontSize: 11 }} axisLine={false} tickLine={false} width={36} />
            <Tooltip />
            <Line type="monotone" dataKey="value" stroke="#1C1917" strokeWidth={1.6} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    )}
  </div>
)

const LivePanel: FC<{ assetId: string }> = ({ assetId }) => {
  const [range, setRange] = useState('1h')
  const [customFrom, setCustomFrom] = useState('')
  const [customTo, setCustomTo] = useState('')
  const [body, setBody] = useState<SeriesBody | null>(null)
  const [status, setStatus] = useState<{ online?: boolean; last_check_in?: string | null; live_enabled?: boolean; version?: string | null } | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let stop = false
    const params = new URLSearchParams()
    if (range === 'custom' && customFrom && customTo) {
      params.set('from', new Date(customFrom).toISOString())
      params.set('to', new Date(customTo).toISOString())
    } else if (range !== 'custom') {
      params.set('preset', range)
    }
    CHARTS.forEach((chart) => params.append('metric', chart.metric))
    params.append('metric', 'fs.used_pct')
    apiFetch(`/api/v1/live/assets/${assetId}?${params.toString()}`)
      .then((data) => { if (!stop) { setBody(data); setError('') } })
      .catch((err: Error) => { if (!stop) setError(err.message || 'Could not load live metrics') })
    apiFetch(`/api/v1/settings/collection/assets/${assetId}`)
      .then((data) => { if (!stop) setStatus(data) })
      .catch(() => {})
    return () => { stop = true }
  }, [assetId, range, customFrom, customTo])

  const filesystems = useMemo(() => {
    const group = body?.series?.['fs.used_pct'] || {}
    return Object.entries(group).map(([series, points]) => ({
      mount: series.replace(/^mount=/, '') || 'disk',
      value: points[points.length - 1]?.value,
    }))
  }, [body])

  const online = Boolean(status?.online)
  return (
    <div className="space-y-8" data-testid="live-panel">
      <div className="flex flex-wrap items-center gap-2">
        {RANGES.map((item) => (
          <button key={item.id} type="button" onClick={() => setRange(item.id)}
            className={`h-8 rounded-lg border px-3 text-[13px] ${range === item.id ? 'border-[#171717] bg-[#171717] text-white' : 'border-[#E6E1D6] bg-white text-[#1C1917]'}`}>
            {item.label}
          </button>
        ))}
        {range === 'custom' && (
          <>
            <input aria-label="From" className="sh-input h-8 bg-white" type="datetime-local" value={customFrom} onChange={(event) => setCustomFrom(event.target.value)} />
            <input aria-label="To" className="sh-input h-8 bg-white" type="datetime-local" value={customTo} onChange={(event) => setCustomTo(event.target.value)} />
          </>
        )}
        <Badge variant="outline" className={`border-0 px-2 py-0.5 text-xs font-medium ${online ? 'bg-[#E3F0E6] text-[#1F6B45]' : 'bg-[#EFEBE4] text-[#57534E]'}`}>
          {online ? 'Online' : 'Offline'}
        </Badge>
        <span className="text-[13px] text-[#57534E]">
          {status?.last_check_in ? `Last seen ${stamp(status.last_check_in)}` : 'No check-in yet'}
          {status?.version ? ` · agent ${status.version}` : ''}
          {body?.resolution ? ` · ${body.resolution}` : ''}
        </span>
      </div>
      {error && <p className="text-sm text-[#B91C1C]">{error}</p>}
      {!body && !error && <p className="text-sm text-[#57534E]">Loading live metrics.</p>}
      {body && Object.keys(body.series || {}).length === 0 && (
        <EmptyState title="No live samples yet" message="Turn on live monitoring for this asset and wait for the always-on agent to check in." />
      )}
      <div className="grid gap-8 lg:grid-cols-2">
        {CHARTS.map((chart) => (
          <ChartCard key={chart.metric} label={chart.label} unit={chart.unit} points={body?.series?.[chart.metric]?.[''] || []} />
        ))}
      </div>
      <div>
        <h3 className="mb-3 text-sm font-semibold text-[#1C1917]">Filesystems</h3>
        {filesystems.length === 0 ? <p className="text-[13px] text-[#57534E]">No filesystem samples in this range.</p> : (
          <table className="sh-table">
            <thead><tr><th>Mount</th><th>Used</th></tr></thead>
            <tbody>
              {filesystems.map((row) => (
                <tr key={row.mount}><td>{row.mount}</td><td>{row.value == null ? '-' : `${row.value.toFixed(1)}%`}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div>
        <h3 className="mb-3 text-sm font-semibold text-[#1C1917]">Top processes</h3>
        {(body?.processes || []).length === 0 ? <p className="text-[13px] text-[#57534E]">No process samples in this range.</p> : (
          <table className="sh-table">
            <thead><tr><th>Process</th><th>CPU</th><th>Memory</th></tr></thead>
            <tbody>
              {(body?.processes || []).map((row) => (
                <tr key={`${row.pid}-${row.name}`}><td>{row.name}</td><td>{row.cpu_pct}%</td><td>{row.mem_pct}%</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

export default LivePanel
