import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import GridLayout, { type Layout } from 'react-grid-layout'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import 'react-grid-layout/css/styles.css'
import { apiFetch } from '@/utils/api'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import EmptyState from '@/components/EmptyState'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

interface Panel {
  id: string
  type: string
  title: string
  metric: string
  aggregation: string
  assets: string[]
  clients: string[]
  thresholds: { value: number; color: string }[]
  layout: { x: number; y: number; w: number; h: number }
}

interface Document {
  time: { preset: string; from?: string | null; to?: string | null }
  refresh: number
  variables: { client: string; asset: string }
  panels: Panel[]
}

interface Dashboard {
  id: string
  name: string
  shared: boolean
  template_key?: string | null
  document: Document
}

const LIVE = new Set(['15m', '1h', '6h'])
const TYPES = ['line', 'area', 'bar', 'stat', 'gauge', 'table', 'heatmap', 'topn']

function aggregate(points: { value: number }[], how: string) {
  if (!points.length) return null
  const values = points.map((point) => point.value)
  if (how === 'min') return Math.min(...values)
  if (how === 'max') return Math.max(...values)
  if (how === 'last') return values[values.length - 1]
  return values.reduce((sum, value) => sum + value, 0) / values.length
}

function PanelView({ panel, points }: { panel: Panel; points: { time: string; value: number }[] }) {
  const value = aggregate(points, panel.aggregation)
  const hit = panel.thresholds.find((item) => value != null && value >= item.value)
  if (panel.type === 'stat' || panel.type === 'gauge') {
    return (
      <div>
        <p className="text-[28px] tabular-nums text-[#1C1917]" style={{ color: hit?.color }}>{value == null ? '-' : value.toFixed(1)}</p>
        {panel.type === 'gauge' && <div className="mt-2 h-2 rounded-full bg-[#E7E3DC]"><div className="h-2 rounded-full bg-[#1C1917]" style={{ width: `${Math.min(100, Math.max(0, value || 0))}%` }} /></div>}
      </div>
    )
  }
  if (panel.type === 'table' || panel.type === 'topn') {
    const rows = panel.type === 'topn' ? [...points].sort((a, b) => b.value - a.value).slice(0, 5) : points.slice(-8)
    return (
      <table className="sh-table">
        <tbody>
          {rows.map((row) => <tr key={row.time}><td>{row.time.slice(11, 16)}</td><td>{row.value.toFixed(1)}</td></tr>)}
        </tbody>
      </table>
    )
  }
  if (panel.type === 'heatmap') {
    return <div className="flex flex-wrap gap-1">{points.slice(-24).map((row) => <span key={row.time} title={row.time} className="h-4 w-4 rounded-[4px]" style={{ background: `rgba(28,25,23,${Math.min(1, row.value / 100)})` }} />)}</div>
  }
  const Chart = panel.type === 'area' ? AreaChart : panel.type === 'bar' ? BarChart : LineChart
  return (
    <div className="h-full min-h-[80px]">
      <ResponsiveContainer width="100%" height="100%">
        <Chart data={points}>
          <CartesianGrid stroke="#E7E3DC" vertical={false} />
          <XAxis dataKey="time" hide />
          <YAxis hide />
          <Tooltip />
          {panel.type === 'area' && <Area dataKey="value" stroke="#1C1917" fill="#E7E0D6" />}
          {panel.type === 'bar' && <Bar dataKey="value" fill="#1C1917" />}
          {panel.type === 'line' && <Line dataKey="value" stroke="#1C1917" dot={false} />}
        </Chart>
      </ResponsiveContainer>
    </div>
  )
}

export default function Dashboards() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [items, setItems] = useState<Dashboard[]>([])
  const [templates, setTemplates] = useState<{ key: string; name: string; description: string }[]>([])
  const [current, setCurrent] = useState<Dashboard | null>(null)
  const [series, setSeries] = useState<Record<string, { time: string; value: number }[]>>({})
  const [width, setWidth] = useState(960)
  const [editing, setEditing] = useState<string | null>(null)
  const [message, setMessage] = useState('')

  const loadList = () => {
    apiFetch('/api/v1/live/dashboards').then((data) => setItems(data.dashboards || [])).catch(() => setItems([]))
    apiFetch('/api/v1/live/dashboards/templates').then((data) => setTemplates(data.templates || [])).catch(() => setTemplates([]))
  }

  useEffect(() => { loadList() }, [])

  useEffect(() => {
    if (!id) { setCurrent(null); return }
    apiFetch(`/api/v1/live/dashboards/${id}`).then(setCurrent).catch(() => setMessage('Could not open that dashboard'))
  }, [id])

  useEffect(() => {
    if (!current) return
    const preset = current.document.time.preset
    let stop = false
    const pull = () => {
      current.document.panels.forEach((panel) => {
        const params = new URLSearchParams({ preset, metric: panel.metric })
        const asset = current.document.variables.asset || panel.assets[0]
        if (!asset) return
        apiFetch(`/api/v1/live/assets/${asset}?${params.toString()}`)
          .then((data) => {
            if (stop) return
            const points = data.series?.[panel.metric]?.[''] || []
            setSeries((prev) => ({ ...prev, [panel.id]: points }))
          })
          .catch(() => {})
      })
    }
    pull()
    const seconds = LIVE.has(preset) ? current.document.refresh : 0
    const timer = seconds ? window.setInterval(pull, seconds * 1000) : 0
    return () => { stop = true; if (timer) window.clearInterval(timer) }
  }, [current])

  const layout: Layout[] = useMemo(() => (current?.document.panels || []).map((panel) => ({
    i: panel.id, x: panel.layout.x, y: panel.layout.y, w: panel.layout.w, h: panel.layout.h,
  })), [current])

  const save = async (next: Dashboard) => {
    await apiFetch(`/api/v1/live/dashboards/${next.id}`, {
      method: 'PUT',
      body: JSON.stringify({ name: next.name, shared: next.shared, document: next.document }),
    })
    setMessage('Dashboard saved.')
  }

  const createFrom = async (key: string, name: string) => {
    const created = await apiFetch('/api/v1/live/dashboards', {
      method: 'POST', body: JSON.stringify({ name, template_key: key, shared: false }),
    })
    loadList()
    navigate(`/dashboards/${created.id}`)
  }

  const onLayout = (next: Layout[]) => {
    if (!current) return
    const panels = current.document.panels.map((panel) => {
      const item = next.find((entry) => entry.i === panel.id)
      return item ? { ...panel, layout: { x: item.x, y: item.y, w: item.w, h: item.h } } : panel
    })
    setCurrent({ ...current, document: { ...current.document, panels } })
  }

  const updatePanel = (panelId: string, patch: Partial<Panel>) => {
    if (!current) return
    setCurrent({
      ...current,
      document: {
        ...current.document,
        panels: current.document.panels.map((panel) => panel.id === panelId ? { ...panel, ...patch } : panel),
      },
    })
  }

  if (!id) {
    return (
      <div className="space-y-8">
        <PageHeader title="Dashboards" subtitle="Drag panels into a layout for a client or an asset. Templates cover the fleet and each host family." />
        {items.length === 0 && <EmptyState title="No dashboards yet" message="Start from a template. You can share the result with the rest of the client." />}
        <div className="flex flex-wrap gap-2">
          {templates.map((item) => (
            <Button key={item.key} type="button" variant="outline" onClick={() => { void createFrom(item.key, item.name) }}>{item.name}</Button>
          ))}
        </div>
        <ul className="space-y-2">
          {items.map((item) => (
            <li key={item.id}>
              <button type="button" className="border-0 bg-transparent p-0 text-[14px] text-[#1C1917]" onClick={() => navigate(`/dashboards/${item.id}`)}>{item.name}</button>
              {item.shared && <span className="ml-2 text-[12px] text-[#57534E]">Shared</span>}
            </li>
          ))}
        </ul>
      </div>
    )
  }

  const preset = current?.document.time.preset || '1h'
  const editor = current?.document.panels.find((panel) => panel.id === editing)
  return (
    <div className="space-y-6">
      <p className="text-[13px] text-[#57534E]">
        <button type="button" className="border-0 bg-transparent p-0" onClick={() => navigate('/dashboards')}>Dashboards</button>
        <span> / {current?.name || 'Dashboard'}</span>
      </p>
      <PageHeader title={current?.name || 'Dashboard'} actions={
        <div className="flex flex-wrap items-center gap-2">
          <AppSelect aria-label="Time range" size="sm" value={preset} onValueChange={(value) => current && setCurrent({ ...current, document: { ...current.document, time: { preset: value }, refresh: LIVE.has(value) ? current.document.refresh : 0 } })}
            options={['15m', '1h', '6h', '24h', '7d', '30d'].map((value) => ({ value, label: value }))} />
          <AppSelect aria-label="Auto refresh" size="sm" value={String(current?.document.refresh || 0)} disabled={!LIVE.has(preset)}
            onValueChange={(value) => current && setCurrent({ ...current, document: { ...current.document, refresh: Number(value) } })}
            options={[{ value: '0', label: 'No refresh' }, { value: '15', label: '15s' }, { value: '30', label: '30s' }, { value: '60', label: '60s' }]} />
          <Button type="button" onClick={() => current && void save(current)}>Save</Button>
          <Button type="button" variant="outline" onClick={() => {
            if (!current) return
            const blob = new Blob([JSON.stringify(current.document, null, 2)], { type: 'application/json' })
            const link = document.createElement('a')
            link.href = URL.createObjectURL(blob)
            link.download = `${current.name}.json`
            link.click()
          }}>Export JSON</Button>
          <label className="text-[13px] text-[#57534E]">Import
            <input aria-label="Import JSON" className="ml-2" type="file" accept="application/json" onChange={(event) => {
              const file = event.target.files?.[0]
              if (!file) return
              void file.text().then((text) => apiFetch('/api/v1/live/dashboards/import', {
                method: 'POST', body: JSON.stringify({ name: file.name.replace(/\.json$/, ''), document: JSON.parse(text) }),
              })).then((created) => navigate(`/dashboards/${created.id}`))
            }} />
          </label>
        </div>
      } />
      {message && <p className="text-sm text-[#44403C]">{message}</p>}
      <div className="flex flex-wrap gap-2">
        <Input aria-label="Client variable" placeholder="Client" value={current?.document.variables.client || ''} onChange={(event) => current && setCurrent({ ...current, document: { ...current.document, variables: { ...current.document.variables, client: event.target.value } } })} className="h-8 w-40 rounded-lg" />
        <Input aria-label="Asset variable" placeholder="Asset" value={current?.document.variables.asset || ''} onChange={(event) => current && setCurrent({ ...current, document: { ...current.document, variables: { ...current.document.variables, asset: event.target.value } } })} className="h-8 w-40 rounded-lg" />
      </div>
      <div ref={(node) => { if (node && node.clientWidth && node.clientWidth !== width) setWidth(node.clientWidth) }}>
        <GridLayout layout={layout} cols={12} rowHeight={28} width={width} onLayoutChange={onLayout} draggableHandle=".panel-title">
          {(current?.document.panels || []).map((panel) => (
            <div key={panel.id} className="overflow-hidden bg-white">
              <button type="button" className="panel-title mb-1 cursor-grab border-0 bg-transparent p-0 text-[13px] text-[#44403C]" onClick={() => setEditing(panel.id)}>{panel.title}</button>
              <PanelView panel={panel} points={series[panel.id] || []} />
            </div>
          ))}
        </GridLayout>
      </div>
      {editor && (
        <div className="grid gap-3 md:grid-cols-3">
          <label className="text-[13px] text-[#44403C]">Title
            <Input aria-label="Panel title" value={editor.title} onChange={(event) => updatePanel(editor.id, { title: event.target.value })} className="mt-1 h-10 rounded-lg" />
          </label>
          <label className="text-[13px] text-[#44403C]">Type
            <AppSelect aria-label="Panel type" className="mt-1 w-full" value={editor.type} onValueChange={(value) => updatePanel(editor.id, { type: value })} options={TYPES.map((value) => ({ value, label: value }))} />
          </label>
          <label className="text-[13px] text-[#44403C]">Metric
            <Input aria-label="Panel metric" value={editor.metric} onChange={(event) => updatePanel(editor.id, { metric: event.target.value })} className="mt-1 h-10 rounded-lg" />
          </label>
          <label className="text-[13px] text-[#44403C]">Aggregation
            <AppSelect aria-label="Aggregation" className="mt-1 w-full" value={editor.aggregation} onValueChange={(value) => updatePanel(editor.id, { aggregation: value })} options={['avg', 'min', 'max', 'last'].map((value) => ({ value, label: value }))} />
          </label>
          <label className="text-[13px] text-[#44403C]">Threshold
            <Input aria-label="Threshold" value={String(editor.thresholds[0]?.value ?? '')} onChange={(event) => updatePanel(editor.id, { thresholds: event.target.value ? [{ value: Number(event.target.value), color: '#B91C1C' }] : [] })} className="mt-1 h-10 rounded-lg" />
          </label>
        </div>
      )}
    </div>
  )
}
